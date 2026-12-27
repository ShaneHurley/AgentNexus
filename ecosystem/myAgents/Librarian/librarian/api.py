"""Application operations shared by the CLI and local agent tools."""
from contextlib import closing
import getpass
import json
import platform
import sqlite3
import time

from .common import Error, digest, require, utc
from .config import policy_for
from .context import build
from .meter import meter_for
from . import (authority, backup as backups, docs_publish, eligibility, graph, history,
               jobs, obligations, onboard as onboard_mod, plans, privacy, records, scan, scope,
               search, store, upgrade, views)


def doctor():
    from .meter import vocabulary_path
    supported = platform.system() in {"Darwin", "Linux"}
    with closing(sqlite3.connect(":memory:")) as db:
        try:
            db.execute("CREATE VIRTUAL TABLE probe USING fts5(body)")
            fts = True
        except sqlite3.OperationalError:
            fts = False
    return {"tokenizer_cache": str(vocabulary_path().parent), "fts5": fts, "python": platform.python_version(), "sqlite": sqlite3.sqlite_version,
            "features": {"descriptor_relative": supported, "offline": True, "stdio_mcp": True,
                         "office_requires_trust": True, "physical_filing": False}}


class Librarian:
    def __init__(self, workspace: str):
        self.ws = store.Workspace(workspace)

    def read(self, operation, *args, **kwargs):
        with self.ws.database() as db, store.transaction(db):
            if operation is not store.status:
                store.assert_reconciled(db)
            return operation(db, self.ws, *args, **kwargs)

    def status(self) -> dict:
        return self.read(store.status)

    def search(self, query: str, limit: int = 20, **filters) -> dict:
        return self.read(search.search, query, limit, **filters)

    def get(self, document_id: str, revision_id: str, chunk_id=None, generation=None,
            project=None, allow_cross_project=False, grantee=None) -> dict:
        return self.read(
            search.get, document_id, revision_id, chunk_id, generation,
            project=project, allow_cross_project=allow_cross_project, grantee=grantee,
        )

    def lookup(self, query: str, mode: str = "auto", limit: int = 20, generation=None,
               project=None, authority=None, allow_cross_project=False, grantee=None,
               cursor=None, direction="both", max_hops=2, document_id=None,
               revision_id=None, compare_with=None, budget: int | None = None,
               meter: str = "bytes", _response=None) -> dict:
        size_fn = None
        if budget is not None:
            require(type(budget) is int and 1 <= budget <= 65536, "INVALID",
                    "Budget must be 1–65536")
            _, measure = meter_for(meter)
            size_fn = measure if _response is None else lambda value: measure(_response(value))

        def lookup_page(db, ws):
            page_limit = limit
            freshness_gap = None
            while True:
                result = search.lookup(
                    db, ws, query, mode=mode, limit=page_limit, generation=generation,
                    project=project, authority=authority, allow_cross_project=allow_cross_project,
                    grantee=grantee, cursor=cursor, direction=direction, max_hops=max_hops,
                    document_id=document_id, revision_id=revision_id, compare_with=compare_with,
                )
                if not result["hits"] and result["generation"] == result["latest_generation"] and (
                    {"no_matching_evidence", "no_exact_match"} & set(result["gaps"])
                ):
                    if freshness_gap is None:
                        state = scan.check_staleness(db, ws)
                        freshness_gap = "inventory_unverified" if grantee else (
                            "inventory_incomplete" if state["incomplete"] else
                            "refresh_required" if state["stale"] else ""
                        )
                    if freshness_gap:
                        result["gaps"] = sorted(
                            (set(result["gaps"]) - {"no_matching_evidence", "no_exact_match"}) | {freshness_gap}
                        )
                if size_fn is None or size_fn(result) <= budget:
                    return result
                suggestions = result.get("suggestions")
                if suggestions:
                    result["omitted_suggestions"] = len(suggestions)
                    del result["suggestions"]
                    if size_fn(result) <= budget:
                        return result
                if page_limit > 1 and result["mode"] in {"exact", "reuse", "history"} and len(result["hits"]) > 1:
                    # Ask lookup to create the matching cursor for the shorter page.
                    page_limit = max(1, len(result["hits"]) // 2)
                    continue
                if result["mode"] in {"compare", "resume", "related"}:
                    # Drop the lowest-ranked entry of the longest list, never its first
                    # (governing) one, and say what was left out.
                    while size_fn(result) > budget:
                        lists = [result.get("hits"), result.get("related"),
                                 *(side.get("hits") for side in result.get("operands") or ()
                                   if isinstance(side, dict))]
                        lists = [item for item in lists if isinstance(item, list) and len(item) > 1]
                        if not lists:
                            break
                        max(lists, key=len).pop()
                        result["omitted_for_budget"] = result.get("omitted_for_budget", 0) + 1
                    if size_fn(result) <= budget:
                        return result
                raise Error("INVALID", "Lookup cannot fit required evidence in the budget",
                            reason="insufficient_budget", minimum_required=size_fn(result), meter=meter)

        return self.read(lookup_page)

    def context(self, task: str, recipe: str, budget: int, meter="bytes", generation=None,
                project=None, grantee: str = "default") -> dict:
        return build(self.ws, task, recipe, budget, meter, generation, project, grantee=grantee)

    def expand(self, packet_id: str, focus: str, budget: int, project=None,
               grantee: str = "default") -> dict:
        return build(self.ws, focus, "reuse", budget, project=project, parent_id=packet_id, grantee=grantee)

    def scan(self, wait: bool, full=False) -> dict:
        return jobs.request_scan(self.ws, wait, full)

    def refresh(self, full: bool = False, paths=None) -> dict:
        return scan.refresh(self.ws, full=full, paths=paths)

    def onboard(self, root: str, workspace: str | None = None, *, preview: bool = False,
                mode: str = "auto", confirm: bool = False, policy: dict | None = None,
                project_name: str | None = None, preview_id: str | None = None,
                expected_fingerprint: str | None = None, shared_paths=None,
                warning_offset: int = 0, warning_limit: int = 100) -> dict:
        require(not (preview and confirm), "INVALID", "Cannot specify both preview and confirm")
        ws_name = workspace or self.ws.name
        if confirm:
            return onboard_mod.confirm_onboarding(
                root, ws_name, preview_id=preview_id, expected_fingerprint=expected_fingerprint,
                mode=mode, policy=policy,
                project_name=project_name, shared_paths=shared_paths,
            )
        return onboard_mod.preview_onboarding(
            root, ws_name, mode=mode, policy=policy, project_name=project_name,
            warning_offset=warning_offset, warning_limit=warning_limit,
        )

    def split_project(self, source_project: str, partitions: dict, reason: str = "Operator split",
                      retire_source: bool = True) -> dict:
        return scope.split_project(self.ws, source_project, partitions, reason=reason, retire_source=retire_source)

    def merge_projects(self, source_projects: list, target_project: str, reason: str = "Operator merge",
                       kind: str = "component_group") -> dict:
        return scope.merge_projects(self.ws, source_projects, target_project, reason=reason, kind=kind)

    def rebind_root(self, path: str, new_project: str, reason: str = "Operator rebind",
                    component_name: str | None = None) -> dict:
        return scope.rebind_root(self.ws, path, new_project, reason=reason, component_name=component_name)

    def share_root(self, path: str, project_ids: list, reason: str = "Operator shared root") -> dict:
        return scope.share_root(self.ws, path, project_ids, reason=reason)

    def undo_boundary_change(self, reason: str = "Operator undo boundary change") -> dict:
        return scope.undo_boundary_change(self.ws, reason=reason)

    def grant_project(self, project_id: str, grantee: str, scope_name: str = "read",
                      reason: str = "Operator grant", actor: str | None = None, **kwargs) -> dict:
        backups.require_not_quarantined(self.ws, "grant_project")
        resolved_scope = kwargs.pop("scope", scope_name)
        require(not kwargs, "INVALID", f"Unexpected arguments: {', '.join(sorted(kwargs))}")
        return scope.grant_project(self.ws, project_id, grantee, scope=resolved_scope, reason=reason, actor=actor)

    def revoke_project_grant(self, grant_id: str, reason: str = "Operator revoked grant") -> dict:
        from . import ledger
        with self.ws.database() as db:
            row = db.execute(
                "SELECT grant_id, revoked_g FROM project_grants WHERE grant_id=?",
                (grant_id,),
            ).fetchone()
        if row is not None and row["revoked_g"] is None:
            # D15 single-authority commit order: advance RestrictionLedger first.
            ledger.workspace_ledger(self.ws).record_restriction(
                "revoke", f"project_grant:{grant_id}", scope="grants"
            )
        return scope.revoke_project_grant(self.ws, grant_id, reason=reason)

    def handoff(self, file: str, key: str) -> dict:
        return records.handoff(self.ws, records.local_json(file), key)

    def review(self, document_id, revision_id, authority, reason):
        return records.review(self.ws, document_id, revision_id, authority, reason)

    def observe(self, document_id, revision_id, command, environment, result, dependencies=None,
                report=None, log=None):
        return records.observe(self.ws, document_id, revision_id, command, environment, result, dependencies,
                               report, log)

    def project_root(self, path, project):
        from .scope import review_root
        return review_root(self.ws, path, project)

    def project_alias(self, alias, project):
        from .scope import review_alias
        return review_alias(self.ws, alias, project)

    def project_unalias(self, alias):
        from .scope import remove_alias
        return remove_alias(self.ws, alias)

    def relate(self, subject, target, relation, basis):
        return records.relate(self.ws, subject, target, relation, basis)

    def reactivate(self, document_id, revision_id, reason):
        return authority.reactivate(self.ws, document_id, revision_id, reason)

    def revoke_link(self, relationship_id, reason):
        return authority.revoke_link(self.ws, relationship_id, reason)

    def waive(self, obligation_id, reason, expected_state=None, expected_version=None):
        return obligations.resolve(self.ws, obligation_id, "waiver", reason, expected_state, expected_version)

    def invalidate(self, obligation_id, reason, expected_state=None, expected_version=None):
        return obligations.resolve(self.ws, obligation_id, "invalidation", reason, expected_state, expected_version)

    def obligations(self, project=None) -> dict:
        def _run(db, ws):
            if project is not None:
                scope.require_project_grant(db, project, grantee="default", scope="read", allow_owner_fallback=True)
                return obligations.listing(db, ws, project)
            res = obligations.listing(db, ws, None)
            if scope._has_any_grants(db) and isinstance(res.get("obligations"), list):
                res = dict(res)
                res["obligations"] = [
                    row for row in res["obligations"]
                    if not row.get("project") or scope.has_active_grant(
                        db, row["project"], grantee="default", scope="read", allow_owner_fallback=False
                    )
                ]
            return res

        return self.read(_run)

    def check_task(self, project, task_id, event_id) -> dict:
        def _run(db, ws):
            if project:
                scope.require_project_grant(db, project, grantee="default", scope="read", allow_owner_fallback=True)
            return eligibility.check_task(db, ws, project, task_id, event_id)

        return self.read(_run)

    def task_show(self, project, task_id) -> dict:
        def _run(db, ws):
            if project:
                scope.require_project_grant(db, project, grantee="default", scope="read", allow_owner_fallback=True)
            return eligibility.task_show(db, ws, project, task_id)

        return self.read(_run)

    def migration_report(self) -> dict:
        return self.read(upgrade.latest_report)

    def export_since_upgrade(self, output) -> dict:
        return upgrade.export_since_upgrade(self.ws, output)

    def map(self) -> dict:
        return views.build_view(self.ws)

    def project_map(self, topic=None, cursor=0, project=None, grantee=None) -> dict:
        def _run(db, ws):
            gen = store.current(db)
            resolved = scope.explicit_project(db, gen, project) if project is not None else None
            eff_grantee = grantee or "default"
            if resolved is not None:
                scope.require_project_grant(
                    db, resolved, grantee=eff_grantee, scope="read", allow_owner_fallback=True
                )
            return views.logical_map(db, ws, topic, cursor, project=resolved, grantee=eff_grantee)

        return self.read(_run)

    def organize(self, scope: str) -> dict:
        return plans.organize(self.ws, scope)

    def layout(self, project: str, profile: str = "github", dry_run: bool = True,
               grantee: str | None = None) -> dict:
        from . import layout as layout_mod
        return layout_mod.preview_layout(
            self.ws, project, profile=profile, dry_run=dry_run, grantee=grantee
        )

    def register(self, relative_path, metadata, idempotency_key, grantee=None) -> dict:
        return jobs.registration(self.ws, relative_path, metadata, idempotency_key, grantee=grantee)

    def job_status(self, job_id: str) -> dict:
        with self.ws.database() as db:
            return jobs.job_status(db, job_id)

    def run_job(self, job_id=None):
        return jobs.run_job(self.ws, job_id)

    def related(self, document_id, edge_types=None, project=None,
                allow_cross_project=False, grantee=None):
        from .authority import authority_assessment
        from .scope import explicit_project, project_roots_at

        require(edge_types is None or (isinstance(edge_types, list) and len(edge_types) <= 6
                                       and set(edge_types) <= records.RELATIONS),
                "INVALID", "Invalid relationship types")
        with self.ws.database() as db, store.transaction(db), self.ws.source() as source:
            store.assert_reconciled(db)
            generation = store.current(db)
            resolved_project = explicit_project(db, generation, project) if project is not None else None
            if resolved_project is not None:
                scope.require_project_grant(
                    db, resolved_project, grantee=grantee or "default", scope="read", allow_owner_fallback=True
                )
            roots = project_roots_at(db, generation)
            candidates = db.execute("""SELECT m.*,r.sha256,r.blob FROM visible_members m JOIN revisions r USING(rev)
              WHERE m.g=? AND m.doc=? AND m.status='indexed' ORDER BY m.path""", (generation, document_id)).fetchall()
            require(candidates, "NOT_FOUND", "Document is not indexed")
            entry = None
            for cand in candidates:
                owner = scope.project_key(db, cand["path"], generation)
                if privacy.is_forgotten(db, owner or "", doc_id=cand["doc"], rev_id=cand["rev"], path=cand["path"]):
                    continue
                if scope.permitted(db, generation, resolved_project, cand["rev"],
                                   allow_cross_project=allow_cross_project, grantee=grantee):
                    entry = cand
                    break
            require(entry is not None, "DENIED", "Document is outside authorized project scope")
            search.verify(self.ws, source, entry)
            result = []
            rows = db.execute("""SELECT m.*,r.sha256,r.blob FROM visible_members m JOIN revisions r USING(rev)
              WHERE m.g=? AND m.doc!=? AND m.status='indexed' AND r.sha256=? ORDER BY m.path LIMIT 50""",
                              (generation, document_id, entry["sha256"]))
            for row in rows:
                owner = scope.project_key(db, row["path"], generation)
                if privacy.is_forgotten(db, owner or "", doc_id=row["doc"], rev_id=row["rev"], path=row["path"]):
                    continue
                if not scope.permitted(db, generation, resolved_project, row["rev"],
                                       allow_cross_project=allow_cross_project, grantee=grantee):
                    continue
                search.verify(self.ws, source, row)
                assessed = authority_assessment(db, row["rev"], row["path"], generation, roots)
                item = {"path": row["path"], "document_id": row["doc"], "revision_id": row["rev"],
                        "authority": assessed["authority"],
                        "requires_review": assessed["requires_review"],
                        "relation": "exact_copy"}
                if assessed["content_matches_superseded_revision"]:
                    item["content_matches_superseded_revision"] = assessed["content_matches_superseded_revision"]
                result.append(item)
            withheld_obsolete = []
            if len(result) < 100:
                safe = graph.safe_neighbors(
                    db, entry["rev"], generation,
                    relations=edge_types, direction="both", max_hops=2, limit=100 - len(result),
                    project_filter=resolved_project, allow_cross_project=allow_cross_project,
                    grantee=grantee,
                )
                withheld_obsolete = safe.get("withheld_obsolete", [])
                for link in safe["neighbors"]:
                    search.verify(self.ws, source, link)
                    assessed = authority_assessment(db, link["revision_id"], link["path"], generation, roots)
                    item = {"path": link["path"], "document_id": link["document_id"],
                            "revision_id": link["revision_id"],
                            "authority": assessed["authority"],
                            "requires_review": assessed["requires_review"],
                            "relation": link["relation"],
                            "direction": link["direction"],
                            "hop": link["hop"]}
                    if assessed["content_matches_superseded_revision"]:
                        item["content_matches_superseded_revision"] = assessed["content_matches_superseded_revision"]
                    result.append(item)
            for item in result:
                item["path"] = views._safe_display_path(item["path"], self.ws.policy)
                if item.get("content_matches_superseded_revision"):
                    item["content_matches_superseded_revision"] = views._sanitize_twin(
                        item["content_matches_superseded_revision"], self.ws.policy)
            payload = {"generation": generation, "related": result}
            if withheld_obsolete:
                payload["withheld_obsolete"] = withheld_obsolete
            return payload

    def history_import(self, project_id: str, *, preview_id: str | None = None) -> dict:
        return history.import_markdown(self.ws, project_id, preview_id=preview_id)

    def history_list(self, project_id: str, rel_path: str | None = None) -> dict:
        return self.read(lambda db, ws: {
            "versions": history.list_versions(
                db, scope.explicit_project(db, store.current(db), project_id), rel_path=rel_path),
        })

    def history_search(self, project_id: str, query: str, limit: int = 20,
                       surface: str = "local", grantee: str = "default") -> dict:
        return self.read(
            lambda db, ws: history.search_history(
                db, scope.explicit_project(db, store.current(db), project_id), query, limit=limit, surface=surface, policy=ws.policy, grantee=grantee
            )
        )

    def history_show(self, project_id: str, version_id: str, surface: str = "local",
                     grantee: str = "default") -> dict:
        return self.read(
            lambda db, ws: history.show_version(
                db, scope.explicit_project(db, store.current(db), project_id), version_id, surface=surface, policy=ws.policy, grantee=grantee
            )
        )

    def history_diff(self, project_id: str, from_version_id: str, to_version_id: str,
                     surface: str = "local", grantee: str = "default") -> dict:
        return self.read(
            lambda db, ws: history.diff_versions(
                db, scope.explicit_project(db, store.current(db), project_id), from_version_id, to_version_id,
                surface=surface, policy=ws.policy, grantee=grantee,
            )
        )

    def history_export(self, project_id: str, version_id: str, output_path: str,
                       grantee: str = "default", redacted: bool = False) -> dict:
        with self.ws.database() as db, store.transaction(db):
            store.assert_reconciled(db)
            project_id = scope.explicit_project(db, store.current(db), project_id)
            return history.export_version(
                db, self.ws, project_id, version_id, output_path, grantee=grantee, redacted=redacted
            )

    def history_verify(self, project_id: str | None = None, raise_on_error: bool = False) -> dict:
        return self.read(
            lambda db, _ws: history.verify_history(db, project_id, raise_on_error=raise_on_error)
        )

    def history_restore_head(self, project_id: str, version_id: str, reason: str,
                             generation: int | None = None,
                             expected_head_version: str | None = None,
                             grantee: str = "default") -> dict:
        with self.ws.writer(), self.ws.database() as db, store.transaction(db, write=True):
            store.assert_reconciled(db)
            project_id = scope.explicit_project(db, store.current(db), project_id)
            return history.restore_version_as_head(
                db, project_id, version_id, reason,
                generation=generation, expected_head_version=expected_head_version, grantee=grantee,
            )

    def history_forget(self, project_id: str, version_id: str, reason: str,
                       actor: str = "local", purge: bool = False) -> dict:
        with self.ws.writer(), self.ws.database() as db:
            if purge:
                privacy.mark_compaction(db)
            with store.transaction(db, write=True):
                store.assert_reconciled(db)
                project_id = scope.explicit_project(db, store.current(db), project_id)
                result = history.forget_version(
                    db, self.ws, project_id, version_id, reason, actor=actor, purge=purge
                )
            if purge and isinstance(result.get("purge"), dict):
                result["purge"]["compaction"] = privacy.compact(db)
        return result

    def enable_forget(self, reason: str) -> dict:
        """Switch forget on for an existing workspace. Recorded with who and why."""
        require(isinstance(reason, str) and 0 < len(reason.strip()) <= 500, "INVALID", "Give a reason")
        with self.ws.writer(), self.ws.database() as db, store.transaction(db, write=True):
            db.execute("INSERT INTO events(plan,created,code) VALUES(NULL,?,?)",
                       (utc(), f"forget-enabled:{getpass.getuser()}:{reason.strip()}"))
        return {"allow_forget": True}

    def forget_preview(self, project_id: str, target_type: str, target_id: str) -> dict:
        with self.ws.database() as db, store.transaction(db):
            project_id = scope.explicit_project(db, store.current(db), project_id)
            return privacy.forget_selection(db, self.ws, project_id, target_type, target_id)

    def forget(self, project_id: str, target_type: str, target_id: str, reason: str, *,
               preview_id: str) -> dict:
        """Deny access, then physically clean up. Needs the id of an unchanged preview."""
        from . import ledger
        with self.ws.writer(), self.ws.database() as db:
            privacy.mark_compaction(db)
            with store.transaction(db, write=True):
                store.assert_reconciled(db)
                project_id = scope.explicit_project(db, store.current(db), project_id)
                selection = privacy.forget_selection(db, self.ws, project_id, target_type, target_id)
                require(selection["preview_id"] == preview_id, "STALE",
                        "The selection changed since the preview. Preview again.")
                # D15 single-authority commit order: record forget restriction first.
                ledger.workspace_ledger(self.ws).record_restriction(
                    "forget", f"{project_id}:{target_type}:{target_id}", scope="forget"
                )
                result = privacy.record_forget_event(
                    db, self.ws, project_id, target_type, target_id, reason, purge=True)
            result["purge"]["compaction"] = privacy.compact(db)
        return result

    def scrub(self) -> dict:
        """Re-redact stored text with today's rules, then clean the catalog files."""
        with self.ws.writer(), self.ws.database() as db:
            privacy.mark_compaction(db)
            with store.transaction(db, write=True):
                changed = privacy.scrub_stored(db, self.ws.policy)
            return {"changed": changed, "compaction": privacy.compact(db),
                    "not_covered": "Upgrade backups, exports and source files are not changed."}

    def compact(self) -> dict:
        """Retry physical cleanup that an earlier purge left pending."""
        with self.ws.writer(), self.ws.database() as db:
            return {"compaction": privacy.compact(db)}

    def docs_status(self, project_id: str | None = None) -> dict:
        return self.read(lambda db, ws: docs_publish.docs_status(db, ws, project_id=project_id))

    def docs_preview(self, project_id: str | None = None, generation: int | None = None,
                     publish: bool = False) -> dict:
        with self.ws.writer(), self.ws.database() as db, store.transaction(db, write=True):
            store.assert_reconciled(db)
            return docs_publish.preview_docs_publish(
                db, self.ws, project_id=project_id, generation=generation, publish=publish
            )

    def docs_build(self, project_id: str | None = None) -> dict:
        return docs_publish.publish_docs(self.ws, project_id=project_id, publish=False)

    def docs_publish(self, project_id: str | None = None, publish: bool = False,
                     preview_id: str | None = None, resolve_conflicts: str | None = None) -> dict:
        return docs_publish.publish_docs(
            self.ws, project_id=project_id, publish=publish,
            preview_id=preview_id, resolve_conflicts=resolve_conflicts,
        )

    def reindex(self) -> dict:
        with self.ws.writer(), self.ws.database() as db, store.transaction(db, write=True):
            search.reindex(db)
            return {"generation": store.current(db)}

    def audit(self) -> dict:
        findings = []
        with self.ws.database() as db, store.transaction(db), self.ws.source() as source:
            gen = store.current(db)
            if db.execute("PRAGMA foreign_key_check").fetchone():
                findings.append("broken-catalog-reference")
            for row in search.member_rows(db, gen):
                search.verify(self.ws, source, row)
                if row["reason"]:
                    findings.append(row["reason"])
            if db.execute("""SELECT 1 FROM chunks c LEFT JOIN chunks_fts f ON f.rowid=c.rowid
              WHERE f.rowid IS NULL LIMIT 1""").fetchone():
                findings.append("missing-index-row")
            if db.execute("""SELECT 1 FROM visible_members WHERE g=? AND status IN ('failed','unstable')
              LIMIT 1""", (gen,)).fetchone():
                findings.append("inventory-incomplete")
            for key, sha in db.execute("SELECT DISTINCT blob,sha256 FROM revisions WHERE blob IS NOT NULL"):
                try:
                    search.verify(self.ws, source, {"blob": key, "sha256": sha}, historical=True)
                except Error:
                    findings.append("missing-or-corrupt-snapshot")
            return {"generation": gen, "findings": sorted(set(findings))}

    def resume(self, project: str, task_id: str | None = None, budget: int = 4096) -> dict:
        from . import briefs
        def _op(db, ws):
            result = briefs.build_brief(db, ws, briefs._owner_check(db, project), task_id=task_id, budget=budget).to_dict()
            rec = backups.read_recovery_status(ws)
            if rec.get("recovery_mode") == "unverified_freshness_read_only":
                result["recovery_warning"] = "unverified_freshness_read_only: re-verify restrictions before mutating or sharing"
            return result
        return self.read(_op)

    def backup(self, output, witness_output=None):
        return backups.backup(self.ws, output, witness_output=witness_output)

    # --- M2: Version families ---
    def family_register(self, family_id: str, project: str, member_id: str, root_ref: str,
                        revision: str, state: str = "candidate") -> dict:
        from . import families
        with self.ws.writer(), self.ws.database() as db, store.transaction(db, write=True):
            return families.register_member(
                db, family_id=family_id, project_id=project, member_id=member_id,
                root_ref=root_ref, revision=revision, state=state,
            )

    def family_select(self, family_id: str, member_id: str, actor: str, reason: str) -> dict:
        from . import families
        with self.ws.writer(), self.ws.database() as db, store.transaction(db, write=True):
            return families.select_active(
                db, family_id=family_id, member_id=member_id, actor=actor,
                reason=reason, g=store.current(db),
            )

    def family_list(self, family_id: str) -> dict:
        from . import families
        return self.read(lambda db, ws: families.list_family(db, family_id))

    # --- M2/M4: Owner methods registry (coupled to RestrictionLedger epoch) ---
    def method_add(self, method_id: str, version: int, body: str, counterexample: str,
                   test_hint: str, collection: str, aliases: list[str], project_id: str,
                   span_id: str, approval_id: str, state: str = "reviewed") -> dict:
        from . import methods
        workspace_uid = self.ws.name
        with self.ws.database() as db:
            if scope._has_table(db, "workspace_identity"):
                row = db.execute("SELECT uid FROM workspace_identity WHERE singleton=1").fetchone()
                if row and row["uid"]:
                    workspace_uid = str(row["uid"])
        ms = methods.workspace_methods(self.ws)
        return ms.add_method(
            method_id=method_id, version=version, body=body, counterexample=counterexample,
            test_hint=test_hint, collection=collection, aliases=aliases,
            workspace_uid=workspace_uid, project_id=project_id,
            span_id=span_id, approval_id=approval_id, state=state,
        )

    def method_grant(self, subject: str, destination: str, collection: str, purpose: str,
                     expiry: str = "2099-12-31T00:00:00Z") -> dict:
        backups.require_not_quarantined(self.ws, "method_grant")
        from . import ledger, methods
        lhead = ledger.workspace_ledger(self.ws).head()
        with self.ws.database() as db:
            gen = store.current(db)
        gid = methods.workspace_methods(self.ws).grant_collection(
            subject=subject, destination=destination, collection=collection,
            purpose=purpose, epoch=lhead["policy_epoch"], generation=gen, expiry=expiry,
        )
        return {"grant_id": gid, "epoch": lhead["policy_epoch"], "generation": gen}

    def method_revoke(self, grant_id: str) -> dict:
        from . import ledger, methods
        # Single-authority D15 commit order: advance RestrictionLedger first.
        ev = ledger.workspace_ledger(self.ws).record_restriction(
            "revoke", f"method_grant:{grant_id}", scope="methods"
        )
        methods.workspace_methods(self.ws).revoke_collection(grant_id)
        return {"revoked": True, "grant_id": grant_id, "policy_epoch": ev["policy_epoch"],
                "restriction_seq": ev["seq"]}

    def method_lookup(self, subject: str, destination: str, purpose: str,
                      collection: str, query: str) -> dict:
        from . import ledger, methods
        lhead = ledger.workspace_ledger(self.ws).head()
        items = methods.workspace_methods(self.ws).lookup(
            subject=subject, destination=destination, purpose=purpose,
            collection=collection, query=query, current_epoch=lhead["policy_epoch"],
        )
        return {"methods": items, "policy_epoch": lhead["policy_epoch"]}

    def method_outcome(self, project: str, method_id: str, version: int,
                       state: str, test_ref: str) -> dict:
        from . import methods
        oid = methods.workspace_methods(self.ws).record_outcome(
            project=project, method_id=method_id, version=version, state=state, test_ref=test_ref,
        )
        return {"outcome_id": oid, "state": state}

    # --- M3: Organized working-copy creation (plan + exclusive APFS publish) ---
    def copy_plan(self, project: str, destination: str, mappings: dict | None = None,
                  profile: str = "github-ready", **options) -> dict:
        from . import copy_plan as cp
        return self.read(lambda db, ws: cp.build_copy_plan(
            db, ws, project, destination=destination, mappings=mappings, profile=profile, **options).to_dict())

    def copy_apply(self, project: str, destination: str, mappings: dict | None = None,
                   profile: str = "github-ready", approve: str | None = None,
                   verify: str | None = None, **options) -> dict:
        backups.require_not_quarantined(self.ws, "copy_apply")
        from . import copy_plan as cp, copy_stage as cs
        with self.ws.writer(), self.ws.database() as db, store.transaction(db, write=True):
            plan = cp.build_copy_plan(db, self.ws, project, destination=destination,
                                      mappings=mappings, profile=profile, **options)
            return cs.stage_and_publish_copy(db, self.ws, project, plan, approve=approve, verify=verify)

    # --- M4: Documentation drift detection (claims & automatic claim_queue) ---
    def claim_add(self, project: str, document_path: str, start_byte: int, end_byte: int,
                  predicate: str, expected: str, unit: str = "", conditions: str = "",
                  date: str = "", locked: bool = False, support_paths: list[str] | None = None) -> dict:
        from . import claim_links
        with self.ws.writer(), self.ws.database() as db, store.transaction(db, write=True):
            return claim_links.register_claim(
                db, self.ws, project=project, document_path=document_path,
                start_byte=start_byte, end_byte=end_byte, predicate=predicate,
                expected=expected, unit=unit, conditions=conditions, date=date,
                locked=locked, support_paths=support_paths or (),
            )

    def claim_refresh(self, project: str | None = None) -> dict:
        from . import claim_links
        with self.ws.writer(), self.ws.database() as db, store.transaction(db, write=True):
            return claim_links.refresh_claim_queue(db, project=project, reason="manual")

    def claim_queue(self, project: str | None = None, state: str | None = "pending") -> dict:
        from . import claim_links
        return self.read(lambda db, ws: {"items": claim_links.list_claim_queue(db, project=project, state=state)})

    def claim_resolve(self, claim_id: str, g: int, action: str = "acknowledge", reason: str = "") -> dict:
        from . import claim_links
        with self.ws.writer(), self.ws.database() as db, store.transaction(db, write=True):
            return claim_links.resolve_claim_queue(db, claim_id, g, action=action, reason=reason)

    # --- M4: Optional manual myVoice snapshot export and return check ---
    def voice_export(self, project: str, draft_id: str, audience: str, output: str,
                     as_of: str | None = None) -> dict:
        backups.require_not_quarantined(self.ws, "voice_export")
        from . import voice
        return self.read(lambda db, ws: voice.export_voice_snapshot(
            db, ws, project=project, draft_id=draft_id, audience=audience,
            output_path=output, as_of=as_of,
        ))

    def voice_verify(self, snapshot: str, draft_return: str) -> dict:
        from . import voice
        return self.read(lambda db, ws: voice.verify_voice_return(
            db, ws, snapshot_path=snapshot, return_path=draft_return,
        ))

    def restriction_head(self) -> dict:
        from . import ledger
        return ledger.workspace_ledger_head_readonly(self.ws)

    def recovery_status(self) -> dict:
        return backups.read_recovery_status(self.ws)

    def recovery_acknowledge(self, reason: str) -> dict:
        return backups.acknowledge_recovery(self.ws, reason)

    def watch(self):
        require(self.ws.policy["watch"], "DENIED", "Watch is disabled by the workspace policy")
        from .watch import POLL_INTERVAL, Reconciler

        watcher = Reconciler(self.ws, self.scan)
        while True:
            watcher.check()
            while self.run_job() is not None:
                pass
            time.sleep(POLL_INTERVAL)
