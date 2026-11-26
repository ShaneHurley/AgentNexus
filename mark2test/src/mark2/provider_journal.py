"""Private bounded provider capture, anchored to immutable local admission evidence."""
from __future__ import annotations

import hashlib
import json
import re

from .errors import require
from .providers.base import ProviderError
from .util import canonical, digest, now

MAX_EVENTS = 256
MAX_LINE = 512_000
MAX_CAPTURE = 1_000_000
MAX_SNAPSHOT = 128_000
ID = re.compile(r"[A-Za-z0-9_.:-]{1,128}\Z")
SECRET_KEYS = {"authorization", "api_key", "api-key", "apikey", "access_token", "accesstoken", "refresh_token", "refreshtoken",
               "token", "auth_token", "id_token", "session_token", "bearer_token", "password", "secret", "client_secret", "clientsecret",
               "private_key", "secret_access_key", "aws_secret_access_key", "credential", "credentials", "reasoning", "analysis", "chain_of_thought"}
SECRET_TEXT = re.compile(r"(?i)(?:bearer\s+[\w.=-]{8,}|\bsk-[\w-]{8,}|(?:api[_-]?key|access[_-]?token|refresh[_-]?token|password|client[_-]?secret)\s*[=:]\s*[\"']?[^\s\"',}]{4,})")


def sensitive(value, depth=0):
    if depth > 20:
        return True
    if isinstance(value, dict):
        return any(str(key).lower() in SECRET_KEYS or sensitive(child, depth+1) for key, child in value.items())
    if isinstance(value, list):
        return any(sensitive(child, depth+1) for child in value)
    if isinstance(value, str):
        if SECRET_TEXT.search(value): return True
        if value.lstrip().startswith(("{", "[")):
            try: return sensitive(json.loads(value), depth+1)
            except (ValueError, RecursionError): pass
    return False


def serialize_request(request):
    # Never copy/deepcopy the live sink into an artifact or a provider prompt.
    return {key: value for key, value in request.__dict__.items() if key not in ("evidence_journal", "prepared_wire")}


class InvocationJournal:
    """Snapshots are immutable artifacts; DB events authenticate each durable head.

    No raw stderr, arbitrary JSON fields, reasoning, or ordinary commentary is
    persisted. Sensitive final envelopes are omitted and cannot be reconciled.
    """
    def __init__(self, store, binding):
        self.store = store
        self.binding = binding
        self.ref = None
        self.failure = None
        self.pending = bytearray()
        self.request = json.loads(store.read_artifact(binding["request_ref"]))
        self.stdout_hash = hashlib.sha256(); self.stderr_hash = hashlib.sha256()
        self.data = {"schema": "provider-journal/v1", "binding": binding, "created_at": now(), "updated_at": now(),
                     "closed": False, "process": {"spawned": False, "local_termination_requested": False}, "events": [], "protocol": [],
                     "stdout_bytes": 0, "stderr_bytes": 0, "capture_invalid": False, "response_omitted": False,
                     "parse_status": "not_validated", "remote_observation": "unknown", "identifiers": {}, "lifecycle": []}
        self.checkpoint()

    def checkpoint(self):
        try:
            self.data["updated_at"] = now()
            self.data["stdout_sha256"] = self.stdout_hash.hexdigest()
            self.data["stderr_sha256"] = self.stderr_hash.hexdigest()
            require(len(canonical(self.data).encode()) <= MAX_SNAPSHOT, "PROVIDER_JOURNAL_BOUND", "Bounded journal exceeded")
            ref = self.store.artifact(self.data)
            with self.store.transaction() as db:
                self.store.event(db, self.binding["task_id"], "provider_journal", operation_key=self.binding["operation_key"], journal_ref=ref)
            self.ref = ref
        except Exception as error:
            self.failure = type(error).__name__
            failed = ProviderError("Provider evidence persistence failed", category="evidence", remote_acceptance="unknown")
            failed.evidence_persistence_error = self.failure
            failed.journal_ref = self.ref
            raise failed from None

    def lifecycle(self, phase, **fields):
        self.data["lifecycle"].append({"phase": phase, "at": now(), **fields})
        self.checkpoint()

    def spawned(self, pid):
        self.data["process"].update(spawned=True, pid=pid, started_at=now())
        self.lifecycle("process_started", pid=pid)

    def feed(self, name, data):
        self.data[name+"_bytes"] += len(data)
        (self.stdout_hash if name == "stdout" else self.stderr_hash).update(data)
        if self.data["stdout_bytes"] + self.data["stderr_bytes"] > MAX_CAPTURE:
            self.data["capture_invalid"] = True
        if name == "stderr":
            # Counts/hash only; provider stderr may contain credential values.
            return
        if self.data["stdout_bytes"] > MAX_CAPTURE:
            self.data["capture_invalid"] = True
            self.pending.clear()
            self.checkpoint()
            return
        self.pending.extend(data)
        while b"\n" in self.pending:
            line, _, tail = self.pending.partition(b"\n")
            self.pending = bytearray(tail)
            self.line(bytes(line))
        if len(self.pending) > MAX_LINE:
            self.data["capture_invalid"] = True
            self.pending.clear()
            self.checkpoint()

    def line(self, raw):
        if len(self.data["events"]) >= MAX_EVENTS:
            if not self.data["capture_invalid"]:
                self.data["capture_invalid"] = True; self.checkpoint()
            return
        info = {"at": now(), "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
        safe = None
        try:
            if len(raw) > MAX_LINE: raise ValueError()
            event = json.loads(raw.decode("utf-8"))
            if not isinstance(event, dict): raise ValueError()
            kind = event.get("type")
            if not isinstance(kind, str) or not re.fullmatch(r"[a-z_.]{1,64}", kind): raise ValueError()
            info["type"] = kind
            safe = {"type": kind}
            for key in ("thread_id", "turn_id", "request_id"):
                if key not in event: continue
                value = event[key]
                if not isinstance(value, str) or not ID.fullmatch(value): raise ValueError()
                if key in {"thread_id", "turn_id"} and key in self.data["identifiers"] and self.data["identifiers"][key] != value:
                    self.data["capture_invalid"] = True
                self.data["identifiers"][key] = value
                safe[key] = value
            if kind.startswith("item."):
                item = event.get("item")
                if not isinstance(item, dict): raise ValueError()
                item_type = item.get("type")
                safe["item"] = {"type": item_type if isinstance(item_type, str) and re.fullmatch(r"[a-z_]{1,64}", item_type) else "unsupported"}
                info["item_type"] = safe["item"]["type"]
                if item_type == "agent_message" and kind == "item.completed":
                    text = item.get("text")
                    if not isinstance(text, str): raise ValueError()
                    try:
                        envelope = json.loads(text)
                    except ValueError:
                        # Preserve the parser's ordinary-vs-structured commentary
                        # distinction without preserving commentary itself.
                        safe["item"]["text"] = "{}" if any(c in text for c in '{}[]"`') else "ordinary commentary omitted"
                    else:
                        if sensitive(envelope) or not self.allowed_envelope(envelope):
                            self.data["response_omitted"] = True
                            safe["item"]["text"] = "sensitive response omitted"
                        else:
                            safe["item"]["text"] = canonical(envelope)
                elif item_type not in {"reasoning", "agent_message"}:
                    self.data["capture_invalid"] = True
            elif kind == "turn.completed":
                usage = event.get("usage")
                if usage is not None:
                    if not isinstance(usage, dict): raise ValueError()
                    safe["usage"] = {key: value if type(value) is int or value is None else "invalid" for key, value in usage.items()
                                     if key in {"input_tokens", "output_tokens", "cached_input_tokens", "cache_write_input_tokens", "reasoning_output_tokens"}}
                self.data["remote_observation"] = "terminal_completion_observed"
            elif kind in {"turn.failed", "error"}:
                self.data["remote_observation"] = "failure_event_observed_acceptance_unknown"
                self.data["capture_invalid"] = True
            elif kind not in {"thread.started", "turn.started"}:
                self.data["capture_invalid"] = True
        except (ValueError, TypeError, UnicodeError, RecursionError):
            info["type"] = "malformed"
            self.data["capture_invalid"] = True
        if safe is not None:
            # Store response material separately in private immutable artifacts.
            # The bounded journal itself contains only protocol-reference hashes.
            try: self.data["protocol"].append(self.store.artifact(safe))
            except Exception as error:
                self.failure = type(error).__name__
                failed = ProviderError("Provider evidence persistence failed", category="evidence", remote_acceptance="unknown")
                failed.evidence_persistence_error = self.failure; failed.journal_ref = self.ref
                raise failed from None
        self.data["events"].append(info)
        self.checkpoint()
        if safe is not None and safe.get('type')=='turn.completed':
            # Capture is already durable. Metering cannot alter effect state.
            from .usage import journal_usage
            try:journal_usage(self.store,self.ref,self.data)
            except Exception:pass


    def allowed_envelope(self, envelope):
        """Only the frozen role/tool contract can enter sensitive response storage.

        Rejected JSON commentary, extra diagnostic fields, and reasoning-shaped
        payloads retain hashes only. This is a privacy filter, not proof of a
        completed response; recovery still runs the complete protocol parser.
        """
        from jsonschema import Draft202012Validator
        try:
            if not isinstance(envelope, dict) or set(envelope) != {"version", "output_json", "tool_calls"} or envelope["version"] != "anx_codex_role_v2": return False
            output = envelope["output_json"]; calls = envelope["tool_calls"]
            if not isinstance(calls, list) or len(calls) > 16 or bool(calls) == (output is not None): return False
            if output is not None:
                schema = self.request.get("output_schema")
                return isinstance(output, str) and isinstance(schema, dict) and Draft202012Validator(schema).is_valid(json.loads(output))
            tools = {tool["name"]: tool for tool in self.request["tools"]}
            seen = set()
            for call in calls:
                if not isinstance(call, dict) or set(call) != {"name", "arguments_json", "call_id"} or call["name"] not in tools: return False
                if not isinstance(call["arguments_json"], str) or not isinstance(call["call_id"], str) or not 0 < len(call["call_id"]) <= 128 or call["call_id"] in seen: return False
                arguments = json.loads(call["arguments_json"])
                if not isinstance(arguments, dict) or not Draft202012Validator(tools[call["name"]]["parameters"]).is_valid(arguments): return False
                seen.add(call["call_id"])
            return True
        except (ValueError, KeyError, TypeError, RecursionError):
            return False

    def process_finished(self, process, *, terminated):
        if self.failure: return
        # A final line need not end with newline. Partial JSON remains invalid.
        if self.pending:
            raw = bytes(self.pending); self.pending.clear(); self.line(raw)
        self.data["process"].update(exit_code=process.returncode if process is not None else None,
                                    local_termination_requested=terminated, ended_at=now())
        self.lifecycle("process_finished", local_termination_requested=terminated)

    def finish(self, *, parsed=False, error=None):
        if self.failure:
            failed = ProviderError("Provider evidence persistence failed", category="evidence", remote_acceptance="unknown")
            failed.evidence_persistence_error = self.failure; failed.journal_ref = self.ref
            raise failed
        self.data["parse_status"] = "validated" if parsed else "not_validated" if error is None else "failed"
        if error is not None:
            self.data["failure"] = {"category": getattr(error, "category", type(error).__name__),
                                    "remote_acceptance": getattr(error, "remote_acceptance", "unknown"),
                                    "reason_code": getattr(error, "reason_code", None)}
        self.data["closed"] = True
        self.checkpoint()


def create(store, task, body, request, *, supplied, route, provider, grant, original_input, input_packet):
    from .providers.account_status import transport_pin
    request_value = serialize_request(request)
    binding = {"project_id": store.project_id, "task_id": task["id"], "run_id": body["run_id"], "operation_key": request.idempotency_key,
               "request_ref": store.artifact(request_value), "request_hash": digest(request_value), "admission_request_ref": store.artifact(supplied),
               "args_hash": digest({"role": request.role, "input": supplied, "route": route}), "epoch": task["epoch"],
               "installation_ref": body["installation_ref"], "plan_hash": body["plan_hash"], "authorization_ref": grant["id"],
               "configuration_ref": store.artifact(provider.configuration()), "transport_hash": transport_pin(provider.configuration()),
               "route_ref": store.artifact(route), "original_input_ref": store.artifact(original_input), "input_packet_ref": store.artifact(input_packet)}
    return InvocationJournal(store, binding)


def latest(store, task_id, key):
    with store.connect() as db:
        rows = db.execute("SELECT body FROM events WHERE task_id=? AND json_extract(body,'$.event')='provider_journal' ORDER BY seq DESC", (task_id,)).fetchall()
    event = next((json.loads(row[0]) for row in rows if json.loads(row[0]).get("operation_key") == key), None)
    require(event is not None, "PROVIDER_EVIDENCE_MISSING", "No runtime-anchored provider journal exists; absence cannot prove a remote outcome")
    return event["journal_ref"], json.loads(store.read_artifact(event["journal_ref"]))


def evidence(store, task_id, key):
    ref, journal = latest(store, task_id, key)
    require(journal["binding"]["task_id"] == task_id and journal["binding"]["operation_key"] == key,
            "PROVIDER_EVIDENCE_BINDING", "Journal does not bind this exact task/operation")
    with store.connect() as db:
        operation=db.execute('SELECT state,result FROM invocations WHERE key=? AND task_id=?',(key,task_id)).fetchone()
        reservation=db.execute('SELECT status,amount FROM budget_reservations WHERE operation_key=? AND task_id=?',(key,task_id)).fetchone()
    record=json.loads(operation['result']) if operation and operation['result'] else {}
    return {"journal_ref": ref, 'operation_state':operation['state'] if operation else None,'result_status':record.get('status'),
            'rejection_ref':record.get('rejection_ref'),'reservation_status':reservation['status'] if reservation else None,
            'reservation_amount':reservation['amount'] if reservation else None,
            "binding": journal["binding"], "created_at": journal["created_at"], "updated_at": journal["updated_at"],
            "closed": journal["closed"], "process": journal["process"], "identifiers": journal["identifiers"], "events": journal["events"],
            "parse_status": journal["parse_status"], "capture_invalid": journal["capture_invalid"], "response_omitted": journal["response_omitted"],
            "remote_observation": journal["remote_observation"], "lifecycle": journal["lifecycle"],
            "sensitive_response": "Private immutable protocol artifacts; this report does not expose response contents", "inference_replayed": False}
