"""Project-scoped provenance retrieval; facts never confer execution authority."""
from __future__ import annotations

import json
from pathlib import PurePosixPath
import uuid

from .contracts import validate
from .errors import require
from .util import canonical, now, relative


class History:
    def __init__(self, store):
        self.store = store

    def add(self, statement, kind, source_hashes, *, evidence_status="observed", source_independent=False, absent_paths=(), task_pin=None, evidence_refs=(), input_scope=None, db=None):
        require(bool(source_hashes) or bool(absent_paths) or task_pin is not None or source_independent and kind == "convention", "HISTORY_SOURCE", "Source-independent facts must be explicitly approved conventions")
        fact = {"schema": "history-fact/v3" if input_scope else "history-fact/v2", "fact_id": str(uuid.uuid4()), "project_id": self.store.project_id,
                "statement": statement, "kind": kind, "source_hashes": source_hashes, "evidence_status": evidence_status,
                "approved_source_independent": source_independent, "created_at": now(), "last_validated_at": now(), "superseded_by": None, "absent_paths": list(absent_paths), "task_pin": task_pin, "evidence_refs": list(evidence_refs)}
        if input_scope:fact.update(input_manifest_ref=input_scope["input_manifest_ref"],input_coverage="selected_exact_paths",outside_paths=input_scope["outside_paths"])
        validate(fact)
        require(not set(source_hashes).intersection(absent_paths), "HISTORY_SOURCE", "A source cannot be both present and absent")
        for ref in evidence_refs:
            self.store.read_artifact(ref)
        if db is not None:
            db.execute("INSERT INTO history_facts VALUES(?,?,?)", (fact["fact_id"], self.store.project_id, canonical(fact)))
        else:
            with self.store.transaction() as connection:
                connection.execute("INSERT INTO history_facts VALUES(?,?,?)", (fact["fact_id"], self.store.project_id, canonical(fact)))
        return fact

    def lookup_facts(self, project_id, source_hashes, *, query="", limit=12, max_characters=8000, allowed_paths=None, input_manifest_ref=None):
        require(project_id == self.store.project_id, "HISTORY_PROJECT", "Cannot retrieve another project's history")
        require(0 < limit <= 50 and 0 < max_characters <= 20000, "HISTORY_BOUND", "History retrieval exceeds context limits")
        with self.store.connect() as db:
            rows = db.execute("SELECT body FROM history_facts WHERE project_id=?", (project_id,)).fetchall()
        from .policy import restrictions, denied
        policy = restrictions(self.store)
        eligible = []
        words = set(query.lower().split())
        for row in rows:
            fact = validate(json.loads(row[0]))
            require(fact["schema"] in {"history-fact/v1", "history-fact/v2", "history-fact/v3"}, "HISTORY_VERSION", "Unsupported history contract")
            if fact["project_id"] != project_id or fact["superseded_by"] is not None:
                continue
            sources = fact["source_hashes"]
            named=set(sources) | set(fact.get("absent_paths",[]))
            if allowed_paths is not None and not named<=set(allowed_paths):continue
            if fact["schema"]=="history-fact/v3" and fact["input_manifest_ref"]!=input_manifest_ref:continue
            if any(denied(path,policy) for path in list(sources) + fact.get("absent_paths", [])):continue
            if not sources and not fact.get("absent_paths") and not fact.get("task_pin") and not (fact["approved_source_independent"] and fact["kind"] == "convention"):
                continue
            if any(source_hashes.get(path) != value for path, value in sources.items()):
                continue
            absent_invalid = False
            for name in fact.get("absent_paths", []):
                relative(name)
                target = self.store.root / name
                # Inventories omit directories, and callers may supply only
                # regular-file hashes. Absence must be checked against every
                # actual filesystem entry, including dangling/ancestor links.
                prefixes = [self.store.root.joinpath(*PurePosixPath(name).parts[:index]) for index in range(1, len(PurePosixPath(name).parts) + 1)]
                if name in source_hashes or target.exists() or any(path.is_symlink() for path in prefixes):
                    absent_invalid = True
                    break
            if absent_invalid:
                continue
            pin = fact.get("task_pin")
            if pin:
                with self.store.connect() as db:
                    current = db.execute("SELECT revision,epoch,status FROM tasks WHERE id=?", (pin["task_id"],)).fetchone()
                if not current or any(current[key] != pin[key] for key in ("revision", "epoch", "status")):
                    continue
            if words and not any(word in fact["statement"].lower() for word in words):
                continue
            eligible.append(fact)
        eligible.sort(key=lambda fact: fact["fact_id"])
        eligible.sort(key=lambda fact: fact["last_validated_at"], reverse=True)
        result, count = [], 0
        for fact in eligible[:limit]:
            count += len(canonical(fact))
            if count > max_characters:
                break
            result.append(fact)
        return result

    def supersede(self, old_id, replacement_id):
        with self.store.transaction() as db:
            replacement = db.execute("SELECT project_id FROM history_facts WHERE id=?", (replacement_id,)).fetchone()
            row = db.execute("SELECT body FROM history_facts WHERE id=? AND project_id=?", (old_id, self.store.project_id)).fetchone()
            require(row and replacement and replacement[0] == self.store.project_id and old_id != replacement_id, "HISTORY_PROJECT", "Supersession must reference distinct facts in this project")
            value = json.loads(row[0])
            value["superseded_by"] = replacement_id
            db.execute("UPDATE history_facts SET body=? WHERE id=?", (canonical(value), old_id))
