# Extracted offline transport regression fixtures; source lineage in THIRD_PARTY_NOTICES.md.
import json
import pwd
from types import SimpleNamespace
import sys
import time
import pytest
from mark2.providers.base import Invocation
from mark2.providers.base import ProviderError
from mark2.providers.codex_subscription import CodexCLIProvider,parse_codex_jsonl,CLI_VERSION,ENVELOPE_VERSION

@pytest.fixture(autouse=True)
def isolate_dispatch_state(tmp_path,monkeypatch):
    monkeypatch.setattr(pwd,"getpwuid",lambda uid:SimpleNamespace(pw_dir=str(tmp_path.resolve())))

def request(**kwargs):
    return Invocation("run","role","prompt",{},"strong",128,"idem",model="pinned-model",**kwargs)
def events(usage=None):
    result=[{"type":"thread.started","thread_id":"thread-1"},{"type":"item.completed","item":{"type":"agent_message","text":json.dumps({"version":ENVELOPE_VERSION,"output_json":json.dumps({"ok":True}),"tool_calls":[]})}},{"type":"turn.completed"}]
    if usage is not None: result[-1]["usage"]=usage
    return [json.dumps(item) for item in result]
def test_completed_and_known_zero():
    result=parse_codex_jsonl(events({"input_tokens":0,"output_tokens":0,"cached_input_tokens":0}),request(),model="pinned-model")
    assert result.output=={"ok":True} and result.usage.total_tokens==0
    assert result.usage.cached_tokens==0 and result.usage.cost_usd is None
    assert result.usage.evidence_status=="reported"
def test_missing_usage_unknown():
    result=parse_codex_jsonl(events(),request(),model="pinned-model")
    assert result.usage.total_tokens is None and result.usage.cost_usd is None
@pytest.mark.parametrize("kind",["command_execution","file_change","mcp_tool_call","web_search","unknown_native_tool"])
def test_native_execution_events_denied(kind):
    rows=events(); rows.insert(0,json.dumps({"type":"item.started","item":{"type":kind}}))
    with pytest.raises(ProviderError) as caught: parse_codex_jsonl(rows,request(),model="pinned-model")
    assert caught.value.reason_code=="native_tool"
    assert caught.value.diagnostics["item_type"]==kind
    assert caught.value.diagnostics["event_sha256"]
def test_codex_configuration_error_item_is_not_labeled_native_tool():
    rows=events();rows.insert(0,json.dumps({"type":"item.completed","item":{"type":"error","message":"[features].shell_zsh_fork is deprecated and ignored"}}))
    with pytest.raises(ProviderError) as caught:parse_codex_jsonl(rows,request(),model="pinned-model")
    assert caught.value.category=="configuration"
    assert caught.value.diagnostics["failure_hint"]=="deprecated_setting"
def test_tool_envelope_only_returns_requests():
    rows=events();rows[1]=json.dumps({"type":"item.completed","item":{"type":"agent_message","text":json.dumps({"version":ENVELOPE_VERSION,"output_json":None,"tool_calls":[{"name":"filesystem.read","arguments_json":json.dumps({"path":"a"}),"call_id":"call-1"}]})}})
    result=parse_codex_jsonl(rows,request(tools=({"name":"filesystem.read"},)),model="pinned-model")
    assert result.tool_calls[0].call_id=="call-1" and result.output is None
    with pytest.raises(ProviderError): parse_codex_jsonl(rows,request(),model="pinned-model")
def test_incomplete_and_output_bounds():
    with pytest.raises(ProviderError): parse_codex_jsonl(events()[:-1],request(),model="pinned-model")
    with pytest.raises(ProviderError): parse_codex_jsonl(events(),request(),model="pinned-model",max_output_bytes=8)
def test_invoke_always_denies_before_subprocess(monkeypatch):
    monkeypatch.setattr("subprocess.Popen",lambda *a,**k:pytest.fail("model process launched"))
    provider=CodexCLIProvider(executable=sys.executable,expected_version=CLI_VERSION,model="pinned-model")
    with pytest.raises(ProviderError) as error: provider.invoke(request())
    assert error.value.remote_acceptance=="rejected" and not error.value.retryable
    assert provider.capabilities.tools is False

def executable(tmp_path,body):
    path=tmp_path/"fake-codex"
    path.write_text("#!"+sys.executable+"\n"+body)
    path.chmod(0o700)
    return path

def test_login_status_probe_and_version(tmp_path):
    path=executable(tmp_path,"import sys\nif sys.argv[1:]==['--version']: print('"+CLI_VERSION+"')\nelif sys.argv[1:]==['login','status']: print('Logged in using ChatGPT',file=sys.stderr)\nelse: raise SystemExit(9)\n")
    provider=CodexCLIProvider(executable=path,model="pinned-model")
    result=provider.diagnostics()
    assert result.version_matches and result.chatgpt_login and not result.supervised_ready
    assert len(result.executable_sha256)==64

def test_version_mismatch_skips_login(tmp_path):
    path=executable(tmp_path,"import sys\nif sys.argv[1:]==['--version']: print('unknown version')\nelse: raise RuntimeError('login must not run')\n")
    result=CodexCLIProvider(executable=path,model="pinned-model").diagnostics()
    assert not result.version_matches and not result.chatgpt_login

@pytest.mark.process_inspection
def test_probe_timeout_kills_descendant(tmp_path):
    import os
    import signal
    pidfile=tmp_path/"child.pid"
    path=executable(tmp_path,"import os,time\npid=os.fork()\nif pid==0:\n time.sleep(5)\nelse:\n open("+repr(str(pidfile))+",'w').write(str(pid))\n time.sleep(5)\n")
    provider=CodexCLIProvider(executable=path,model="pinned-model",probe_timeout=1.0)
    start=time.monotonic()
    with pytest.raises(ProviderError) as error: provider.diagnostics()
    assert error.value.category=="deadline" and time.monotonic()-start<3
    pid=int(pidfile.read_text())
    # ESRCH proves the process group was terminated; orphan zombies may briefly
    # retain a PID, so an external inspection can distinguish them from running.
    import subprocess
    state=subprocess.run(['ps','-o','stat=','-p',str(pid)],capture_output=True,text=True).stdout.strip()
    assert not state or state.startswith('Z')

def test_probe_bounded_output_and_sanitized_errors(tmp_path):
    path=executable(tmp_path,"print('private-details'*10000)")
    with pytest.raises(ProviderError) as error: CodexCLIProvider(executable=path,model="pinned-model",max_probe_bytes=100).diagnostics()
    assert "private-details" not in str(error.value)

def test_executable_digest_mismatch_before_spawn(monkeypatch):
    monkeypatch.setattr("subprocess.Popen",lambda *a,**k:pytest.fail("untrusted binary launched"))
    with pytest.raises(ProviderError): CodexCLIProvider(executable=sys.executable,model="pinned-model",expected_executable_sha256="0"*64).diagnostics()

import hashlib

def pinned(tmp_path,body):
    path=executable(tmp_path,body)
    catalog=tmp_path/"catalog.json"
    catalog.write_text(json.dumps({"models":[{"slug":"pinned-model","display_name":"Pinned model","shell_type":"disabled","apply_patch_tool_type":None,"node_repl_disabled":True,"tool_mode":"direct","experimental_supported_tools":[],"supports_search_tool":False,"include_skills_usage_instructions":False,"include_plugin_usage_instructions":False,"include_apps_usage_instructions":False}]}))
    provider = CodexCLIProvider(executable=path,model="pinned-model",expected_executable_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),catalog_path=catalog,expected_catalog_sha256=hashlib.sha256(catalog.read_bytes()).hexdigest())
    # Synthetic transport-contract tests explicitly stub the independent
    # account-source qualification. This is not real CLI certification.
    provider.observation_context_qualified = lambda: True
    return provider

def test_pinned_invocation_structured_result(tmp_path):
    body="import sys,json\nif sys.argv[1:]==['--version']: print('"+CLI_VERSION+"')\nelif sys.argv[1:]==['login','status']: print('Logged in using ChatGPT')\nelse:\n " + "\n ".join("print("+repr(line)+")" for line in events({"input_tokens":2,"output_tokens":3,"cached_input_tokens":1,"cache_write_input_tokens":4,"reasoning_output_tokens":2}))+"\n"
    provider=pinned(tmp_path,body)
    assert provider.diagnostics().supervised_ready
    result=provider.invoke(request())
    assert result.output=={"ok":True} and result.usage.total_tokens==5
    assert result.usage.cached_tokens==1 and result.usage.cache_creation_tokens==4 and result.usage.reasoning_tokens==2

def test_catalog_changed_fail_closed(tmp_path):
    provider=pinned(tmp_path,"raise RuntimeError('must not launch')")
    provider.catalog_path.write_text("{}")
    with pytest.raises(ProviderError):provider.invoke(request())

def test_exact_security_settings_and_no_user_overrides(tmp_path):
    provider=pinned(tmp_path,"pass")
    settings=provider.security_settings()
    assert "shell_zsh_fork" not in settings["features"]
    assert settings["features"]["skip_host_skill_discovery"] is True
    assert all(v is False for k,v in settings["features"].items() if k!="skip_host_skill_discovery")
    assert settings["mcp_servers"]=={} and settings["plugins"]=={}
    assert settings["web_search"]=="disabled" and settings["model_provider"]=="openai"
    assert len(provider.security_config_sha256)==64
    with pytest.raises(ProviderError): provider.invoke(request(provider_options={"sandbox":"danger-full-access"}))

def test_native_jsonl_rejected_in_pinned_invocation(tmp_path):
    rows=[json.dumps({"type":"item.started","item":{"type":"command_execution"}})]
    body="import sys\nif sys.argv[1:]==['--version']: print('"+CLI_VERSION+"')\nelif sys.argv[1:]==['login','status']: print('Logged in using ChatGPT')\nelse: print("+repr(rows[0])+")\n"
    provider=pinned(tmp_path,body)
    with pytest.raises(ProviderError) as error:provider.invoke(request())
    assert error.value.category=="security" and error.value.remote_acceptance=="unknown"

def test_cancel_active_process_remote_unknown(tmp_path):
    import threading
    provider=pinned(tmp_path,"import sys,time\nif sys.argv[1:]==['--version']: print('"+CLI_VERSION+"')\nelif sys.argv[1:]==['login','status']: print('Logged in using ChatGPT')\nelse: time.sleep(5)\n")
    errors=[]
    def invoke():
        try: provider.invoke(request())
        except ProviderError as error: errors.append(error)
    worker=threading.Thread(target=invoke);worker.start()
    try:
        stop=time.monotonic()+10
        while "idem" not in provider._active and worker.is_alive() and time.monotonic()<stop:time.sleep(.01)
        assert "idem" in provider._active,errors
        assert provider.cancel("idem")=="local_terminated_remote_unknown"
        worker.join(10)
        assert not worker.is_alive() and errors[0].category=="cancelled"
        assert errors[0].remote_acceptance=="unknown"
        assert provider.cancel("missing")=="unknown"
    finally:
        provider.cancel("idem")
        worker.join(10)
        assert not worker.is_alive(),"test-owned invocation did not terminate"

def test_pinned_invocation_deadline_before_spawn(tmp_path,monkeypatch):
    provider=pinned(tmp_path,"pass")
    monkeypatch.setattr("subprocess.Popen",lambda *a,**k:pytest.fail("expired invocation launched"))
    with pytest.raises(ProviderError) as error:provider.invoke(request(deadline=time.time()-1))
    assert error.value.category=="deadline" and error.value.remote_acceptance=="rejected"

def test_role_schema_validation():
    req=request(output_schema={"type":"object","properties":{"ok":{"type":"string"}},"required":["ok"],"additionalProperties":False})
    with pytest.raises(ProviderError):parse_codex_jsonl(events(),req,model="pinned-model")


@pytest.mark.parametrize("diagnostic,category",[("You've hit your usage limit. PRIVATE-CREDENTIAL","account_limit"),("Invalid API key PRIVATE-CREDENTIAL","authorization"),("Invalid schema PRIVATE-CREDENTIAL","configuration"),("unexpected PRIVATE-CREDENTIAL","transport")])
def test_nonzero_exit_has_sanitized_classification(tmp_path,diagnostic,category):
    body="\n".join(["import sys", "if sys.argv[1:]==['--version']: print("+repr(CLI_VERSION)+")", "elif sys.argv[1:]==['login','status']: print('Logged in using ChatGPT')", "else:", " print("+repr(diagnostic)+",file=sys.stderr)", " raise SystemExit(1)"])
    provider=pinned(tmp_path,body)
    with pytest.raises(ProviderError) as error:provider.invoke(request())
    assert error.value.category==category
    assert error.value.remote_acceptance=="unknown" and error.value.retryable is False
    assert "PRIVATE-CREDENTIAL" not in str(error.value)
    assert len(error.value.diagnostics["output_sha256"])==64

def test_envelope_literal_fields_have_explicit_string_types(tmp_path):
    provider=pinned(tmp_path,"pass")
    schema=provider._schema(request(tools=({"name":"filesystem.read","parameters":{"type":"object","properties":{"path":{"type":"string"}},"required":["path"],"additionalProperties":False}},)))
    assert schema["properties"]["version"]["type"]=="string"
    tool=schema["properties"]["tool_calls"]["items"]["anyOf"][0]
    assert tool["properties"]["name"]["type"]=="string"


def test_authentication_method_mismatch_never_launches_forced_login_inference(tmp_path):
    marker=tmp_path/'inference-must-not-start'
    body="import sys\nif sys.argv[1:]==['--version']: print("+repr(CLI_VERSION)+")\nelif sys.argv[1:]==['login','status']: print('Logged in using an API key')\nelse: open("+repr(str(marker))+",'w').write('bad')\n"
    provider=pinned(tmp_path,body)
    with pytest.raises(ProviderError) as caught:provider.invoke(request())
    assert caught.value.remote_acceptance=='rejected'
    assert not marker.exists()


def test_unqualified_account_context_blocks_direct_transport_before_auth_or_model_process(tmp_path,monkeypatch):
    provider=pinned(tmp_path,"raise RuntimeError('no process permitted')")
    provider.observation_context_qualified=lambda:False
    monkeypatch.setattr("subprocess.Popen",lambda *args,**kwargs:pytest.fail("unqualified account context launched a process"))
    with pytest.raises(ProviderError) as error:provider.invoke(request())
    assert error.value.category=="security" and error.value.remote_acceptance=="rejected"


def test_popen_oserror_before_spawn_classified_as_rejected(tmp_path, monkeypatch):
    import subprocess
    provider = pinned(tmp_path, "import sys\nif sys.argv[1:]==['--version']: print('" + CLI_VERSION + "')\nelif sys.argv[1:]==['login','status']: print('Logged in using ChatGPT')\nelse: pass\n")
    assert provider.diagnostics().supervised_ready
    real_popen = subprocess.Popen
    def fail_popen(cmd, *args, **kwargs):
        if any("output.schema.json" in str(arg) for arg in cmd):
            raise FileNotFoundError(2, "No such file or directory: /secret/path/to/binary")
        return real_popen(cmd, *args, **kwargs)
    monkeypatch.setattr("subprocess.Popen", fail_popen)
    with pytest.raises(ProviderError) as error:
        provider.invoke(request())
    assert error.value.category == "transport"
    assert error.value.remote_acceptance == "rejected"
    assert error.value.retryable is False
    assert error.value.diagnostics["process_started"] is False
    assert error.value.diagnostics["remote_acceptance_possible"] is False
    assert error.value.diagnostics["os_error"] == "FileNotFoundError"
    assert error.value.diagnostics["errno"] == 2
    assert "/secret/path" not in str(error.value)
    assert "/secret/path" not in json.dumps(error.value.diagnostics)


def test_post_start_oserror_retains_unknown_remote_acceptance(tmp_path, monkeypatch):
    import os
    body = "import sys,time\nif sys.argv[1:]==['--version']: print('" + CLI_VERSION + "')\nelif sys.argv[1:]==['login','status']: print('Logged in using ChatGPT')\nelse: time.sleep(5)\n"
    provider = pinned(tmp_path, body)
    assert provider.diagnostics().supervised_ready
    real_read = os.read
    def failing_read(fd, n):
        # Only fail once the model invocation subprocess is active
        if "idem" in provider._active:
            raise OSError(5, "Input/output error")
        return real_read(fd, n)
    monkeypatch.setattr("os.read", failing_read)
    with pytest.raises(ProviderError) as error:
        provider.invoke(request())
    assert error.value.category == "transport"
    assert error.value.remote_acceptance == "unknown"
    assert error.value.retryable is False
    assert error.value.diagnostics["process_started"] is True
    assert error.value.diagnostics["remote_acceptance_possible"] is True
    assert error.value.diagnostics["os_error"] == "OSError"
    assert error.value.diagnostics["errno"] == 5


def test_prepared_wire_stale_mutation_fails_before_spawn(tmp_path, monkeypatch):
    """S4: If request is mutated after preparation, invoke raises REQUEST_ENVELOPE_STALE before spawn."""
    monkeypatch.setattr("subprocess.Popen", lambda *a, **k: pytest.fail("mutated request launched a process"))
    provider = pinned(tmp_path, "pass")
    req = request()
    prepared = provider.prepare_wire(req)
    # Attach valid prepared wire, then mutate request
    from dataclasses import replace
    inv = replace(req, prepared_wire=prepared, prompt="mutated prompt text")
    with pytest.raises(ProviderError) as error:
        provider.invoke(inv)
    assert getattr(error.value, "code", None) == "REQUEST_ENVELOPE_STALE" or error.value.reason_code == "REQUEST_ENVELOPE_STALE"
    assert error.value.remote_acceptance == "rejected"


def test_prepared_wire_exact_bytes_captured_and_missing_prep_compatible(tmp_path):
    """S4: Subprocess receives exact prepared prompt and schema; missing prepared_wire is prepared locally."""
    captured_stdin = tmp_path / "captured_stdin.txt"
    captured_schema = tmp_path / "captured_schema.txt"
    events_lines = events()
    body = (
        "import sys, pathlib, json\n"
        "if sys.argv[1:]==['--version']: print('" + CLI_VERSION + "')\n"
        "elif sys.argv[1:]==['login','status']: print('Logged in using ChatGPT')\n"
        "else:\n"
        " schema_path = sys.argv[sys.argv.index('--output-schema')+1]\n"
        " pathlib.Path(" + repr(str(captured_schema)) + ").write_bytes(pathlib.Path(schema_path).read_bytes())\n"
        " pathlib.Path(" + repr(str(captured_stdin)) + ").write_bytes(sys.stdin.buffer.read())\n"
        " " + "\n ".join("print(" + repr(line) + ")" for line in events_lines) + "\n"
    )
    provider = pinned(tmp_path, body)
    req = request()
    prepared = provider.prepare_wire(req)
    from dataclasses import replace
    inv = replace(req, prepared_wire=prepared)
    res = provider.invoke(inv)
    assert res.output == {"ok": True}
    assert captured_stdin.read_bytes() == prepared.prompt_text.encode("utf-8")
    assert captured_schema.read_bytes() == prepared.schema_text.encode("utf-8")

    # Missing prepared_wire compatibility: direct invoke prepares locally
    captured_stdin.unlink()
    captured_schema.unlink()
    res2 = provider.invoke(req)
    assert res2.output == {"ok": True}
    assert captured_stdin.read_bytes() == prepared.prompt_text.encode("utf-8")
    assert captured_schema.read_bytes() == prepared.schema_text.encode("utf-8")


def test_serialize_request_excludes_prepared_wire():
    """S4: serialize_request excludes prepared_wire and evidence_journal."""
    from mark2.provider_journal import serialize_request
    from mark2.providers.base import PreparedWire
    from dataclasses import replace
    prep = PreparedWire(prompt_text="p", schema_text="s", max_output_tokens=8192)
    req = replace(request(), prepared_wire=prep)
    serialized = serialize_request(req)
    assert "prepared_wire" not in serialized
    assert "evidence_journal" not in serialized




