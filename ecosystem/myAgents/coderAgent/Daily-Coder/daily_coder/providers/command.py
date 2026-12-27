import json, os, shlex, subprocess
from .base import Provider
from ..models import InvocationResult, TokenUsage, ToolCall


def _opt_int(value):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"invalid integer token count: {value!r}")
    return value


class CommandProvider(Provider):
    """Launches a configured executable once per role attempt."""
    name="command"
    def __init__(self,command,timeout=600): self.command=shlex.split(command); self.timeout=timeout
    def invoke(self,request):
        payload={"run_id":request.run_id,"role":request.role,"prompt":request.prompt,"input_packet":request.input_packet,
                 "model_tier":request.model_tier,"model":request.model,"max_output_tokens":request.max_output_tokens,
                 "idempotency_key":request.idempotency_key,"tools":list(request.tools),
                 "tool_results":list(request.tool_results),"turn":request.turn,"output_schema":request.output_schema}
        env={k:v for k,v in {"PATH":os.environ.get("PATH",""),"SYSTEMROOT":os.environ.get("SYSTEMROOT",""),
                     "HOME":os.environ.get("HOME",""),"PYTHONIOENCODING":"utf-8"}.items() if v}
        cp=subprocess.run(self.command,input=json.dumps(payload),capture_output=True,text=True,timeout=self.timeout,env=env)
        if cp.returncode: raise RuntimeError(f"provider failed: {cp.stderr[-2000:]}")
        obj=json.loads(cp.stdout)
        calls=[ToolCall(name=c["name"],arguments=c.get("arguments") or {},call_id=c.get("call_id","")) for c in (obj.get("tool_calls") or [])]
        usage_obj=obj.get("usage") if isinstance(obj.get("usage"), dict) else {}
        in_tok=_opt_int(obj.get("input_tokens", usage_obj.get("input_tokens")))
        out_tok=_opt_int(obj.get("output_tokens", usage_obj.get("output_tokens")))
        tot_tok=_opt_int(obj.get("total_tokens", usage_obj.get("total_tokens")))
        cached_tok=_opt_int(obj.get("cached_tokens", usage_obj.get("cached_tokens")))
        reason_tok=_opt_int(obj.get("reasoning_tokens", usage_obj.get("reasoning_tokens")))
        cost_usd=obj.get("cost_usd", usage_obj.get("cost_usd"))
        ev_status=obj.get("evidence_status", usage_obj.get("evidence_status"))
        if ev_status is None:
            ev_status="reported" if (in_tok is not None and out_tok is not None) else "unknown"
        usage=TokenUsage(input_tokens=in_tok,output_tokens=out_tok,total_tokens=tot_tok,
                         cached_tokens=cached_tok,reasoning_tokens=reason_tok,
                         cost_usd=cost_usd,evidence_status=ev_status)
        return InvocationResult(output=obj.get("output") if not calls else None,tool_calls=calls,
                                input_tokens=in_tok,output_tokens=out_tok,usage=usage,
                                model=obj.get("model","command-adapter"))
