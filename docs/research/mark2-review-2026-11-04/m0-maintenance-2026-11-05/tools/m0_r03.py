from pathlib import Path
import json
root=Path('/Users/shurley/Documents/AgentNexus/mark 2');src=root/'src/mark2'
p=src/'providers/base.py';s=p.read_text().replace('    cache_creation_tokens: int | None = None','    cache_creation_tokens: int | None = None\n    cached_input_is_subset: bool | None = None\n    reasoning_output_is_subset: bool | None = None',1);s=s.replace('        if self.total_tokens is None', '''        for flag,child,parent in ((self.cached_input_is_subset,self.cached_tokens,self.input_tokens),(self.reasoning_output_is_subset,self.reasoning_tokens,self.output_tokens)):
            if flag is not None and type(flag) is not bool:raise ValueError("invalid usage subset semantics")
            if flag is True and child is not None and parent is not None and child>parent:raise ValueError("usage subset exceeds parent")
        if self.total_tokens is None''',1);p.write_text(s)
p=src/'providers/codex_subscription.py';s=p.read_text().replace('cost_usd=None,evidence_status="reported" if usage else "unknown")','cost_usd=None,evidence_status="reported" if usage else "unknown",cached_input_is_subset=True,reasoning_output_is_subset=True)',1);p.write_text(s)
p=src/'dispatch.py';s=p.read_text().replace('    admitted = False\n','    admitted = False\n    from .usage import best_effort as observe_usage\n    usage_configuration_ref = digest(chosen)\n',1)
s=s.replace('        admitted = True\n','''        admitted = True
        observe_usage(store,task_id,key,configuration_ref=usage_configuration_ref,source_event='admitted',disposition='admitted_not_invoked',requested_model=chosen['model'])
''',1)
s=s.replace('        result = provider.invoke(request)','''        # Configuration pin is stable across admission, journal and recovery.
        if journal is not None:usage_configuration_ref=journal.binding['configuration_ref']
        observe_usage(store,task_id,key,configuration_ref=usage_configuration_ref,source_event='invoke_started',disposition='provider_acceptance_unknown',requested_model=chosen['model'])
        result = provider.invoke(request)
        observe_usage(store,task_id,key,configuration_ref=usage_configuration_ref,source_event='invocation_result',disposition='returned_pending_validation',usage=result.usage,requested_model=chosen['model'])''',1)
# Admission fallback configuration uses same provider configuration as journal.
s=s.replace('    usage_configuration_ref = digest(chosen)','    usage_configuration_ref = store.artifact(provider.configuration()) if callable(getattr(provider,"configuration",None)) else digest(chosen)',1)
s=s.replace('        return {"output": result.output, "tool_calls": calls, "record": record,', '''        observe_usage(store,task_id,key,configuration_ref=usage_configuration_ref,source_event='validated',disposition='completed',usage=result.usage,requested_model=chosen['model'])
        return {"output": result.output, "tool_calls": calls, "record": record,''',1)
s=s.replace('    except ProviderError as error:\n        if admitted', '''    except ProviderError as error:
        if admitted:
            observe_usage(store,task_id,key,configuration_ref=usage_configuration_ref,source_event='error:'+error.category,disposition='rejected_before_acceptance' if error.remote_acceptance=='rejected' else 'outcome_unknown',usage=getattr(getattr(error,'response',None),'usage',None),requested_model=chosen['model'])
        if admitted''',1)
s=s.replace('    except BaseException as error:\n        if admitted', '''    except BaseException as error:
        if admitted:
            observe_usage(store,task_id,key,configuration_ref=usage_configuration_ref,source_event='error:'+getattr(error,'code',type(error).__name__),disposition='rejected_completed_output' if rejected_result else 'outcome_unknown',requested_model=chosen['model'])
        if admitted''',1)
p.write_text(s)
p=src/'provider_journal.py';s=p.read_text().replace('        self.data["events"].append(info)\n        self.checkpoint()','''        self.data["events"].append(info)
        self.checkpoint()
        if safe is not None and safe.get('type')=='turn.completed':
            # Capture is already durable. Metering cannot alter effect state.
            from .usage import journal_usage
            try:journal_usage(self.store,self.ref,self.data)
            except Exception:pass
''',1);p.write_text(s)
p=src/'provider_outcomes.py';s=p.read_text().replace('    return record\n','''    from .usage import best_effort
    best_effort(store,task_id,key,configuration_ref=binding['configuration_ref'],source_event='rejected_result',disposition='rejected_completed_output',usage=result.usage,raw_usage_ref=response_ref,requested_model=proof['request'].model)
    return record
''',1);p.write_text(s)
p=src/'acceptance.py';s=p.read_text();a=s.index('    reported_usage =');b=s.index('    from .telemetry import observations',a);s=s[:a]+'''    from .usage import aggregate
    episode_usage = aggregate(store,task_id)
    provider_tokens = episode_usage['totals']['total_tokens']
'''+s[b:];s=s.replace('"additional_cash_usd": 0, "provider_attempts": len(provider_results), "status": "reported" if provider_tokens is not None else "unknown_provider_usage" if provider_results else "no provider invocation in this gateway run"','"additional_cash_usd": episode_usage["totals"]["cost_usd"], "additional_cash_policy_allowance_usd": grant["additional_cash_allowance_usd"], "provider_attempts": episode_usage["provider_attempts"], "status": episode_usage["status"], "episode": episode_usage');p.write_text(s)
# Keep immutable budget-assessment/v1 closed; expose a distinct read-only accessor.
p=src/'budgeting.py';p.write_text(p.read_text()+'''\n\ndef usage_assessment(store,task_id):
    """Episode metering is distinct from operation capacity and time forecasts."""
    from .usage import aggregate
    return aggregate(store,task_id)
''')
p=src/'telemetry.py';p.write_text(p.read_text()+'''\n\ndef usage_observations(store,task_id):
    """Provider/host metering is separate from overlapping wall intervals."""
    from .usage import aggregate
    return aggregate(store,task_id)
''')
nullable=lambda t:{'type':[t,'null']}
props={name:nullable('string') for name in ['configuration_ref','raw_usage_ref','requested_model','confirmed_model','attribution_ref']}
props.update({name:{'type':'string','minLength':1} for name in ['id','project_id','task_id','operation_key','source_event','disposition','observed_at']})
props.update(schema={'const':'usage-observation/v1'},scope={'enum':['runtime','host']},measurement_status={'enum':['unknown','estimated','reported','reconciled']},identity_status={'enum':['requested_only','confirmed']},execution_authority={'const':'none'},usage={'type':'object','properties':{name:{'type':['integer' if name!='cost_usd' else 'number','null'],'minimum':0} for name in ['input_tokens','output_tokens','total_tokens','cached_tokens','reasoning_tokens','cache_creation_tokens','cost_usd']},'required':['input_tokens','output_tokens','total_tokens','cached_tokens','reasoning_tokens','cache_creation_tokens','cost_usd'],'additionalProperties':False},prompt_utf8_bytes={**nullable('integer'),'minimum':0},estimated_input_tokens={**nullable('integer'),'minimum':0},estimated_credits={'type':'null'},included_allowance={'type':'null'},overlap_operation_keys={'type':'array','items':{'type':'string'}},cached_input_is_subset=nullable('boolean'),reasoning_output_is_subset=nullable('boolean'))
schema={'$schema':'https://json-schema.org/draft/2020-12/schema','$id':'https://mark2.local/contracts/usage-observation/v1','type':'object','properties':props,'required':list(props),'additionalProperties':False};(src/'resources/schemas/usage-observation.v1.json').write_text(json.dumps(schema,indent=2)+'\n')
