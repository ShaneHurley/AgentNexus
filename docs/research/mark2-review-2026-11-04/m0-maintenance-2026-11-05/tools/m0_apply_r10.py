from pathlib import Path
import shutil,json
src=Path('/Users/shurley/Documents/AgentNexus/mark 2/src/mark2')
shutil.copyfile('/tmp/m0_diagnostics.py',src/'diagnostics.py')
p=src/'cli.py';s=p.read_text().replace('        if name == "installation":','        if name == "status":\n            p.add_argument("--task", help="Explain one preserved task and its next safe action")\n        if name == "installation":',1)
s=s.replace('    if name == "status":\n        with store.connect() as db:', '    if name == "status":\n        from .diagnostics import actionable_status\n        if args.task:return actionable_status(store,args.task)\n        with store.connect() as db:',1)
s=s.replace('            task["provider_bindings"] = status_summary(store, task["id"])','''            try:task["provider_bindings"] = status_summary(store, task["id"])
            except Mark2Error as error:task['provider_binding_error']=error.code
            task['actionable_status']=actionable_status(store,task['id'])''',1)
s=s.replace('def main(argv=None):','''def _actionable_error(args,error):
    if not getattr(args,'task',None):return None
    try:
        from .state import Store
        from .diagnostics import actionable_status
        return actionable_status(Store(args.project),args.task,error=error)
    except (Mark2Error,OSError,ValueError,KeyError,TypeError,sqlite3.Error) as problem:
        return {'diagnostic_error':getattr(problem,'code',type(problem).__name__)}


def main(argv=None):''',1)
s=s.replace('        print(json.dumps(payload, ensure_ascii=False))','        diagnostic=_actionable_error(args,error)\n        if diagnostic is not None:payload["actionable_status"]=diagnostic\n        print(json.dumps(payload, ensure_ascii=False))')
p.write_text(s)
string={'type':'string'};nullable={'type':['string','null']};strings={'type':'array','items':string}
obj=lambda props:{'type':'object','properties':props,'required':list(props),'additionalProperties':False}
action=obj({'kind':{'enum':['COMMAND','OPERATOR','NONE']},'description':{'type':'string','minLength':1},'command_argv':{'type':['array','null'],'items':string},'required_artifact':nullable,'requires_authority':{'type':'boolean'}})
action['allOf']=[{'if':{'properties':{'kind':{'const':'COMMAND'}}},'then':{'properties':{'command_argv':{'type':'array','items':string,'minItems':6}}},'else':{'properties':{'command_argv':{'type':'null'}}}}]
props={'schema':{'const':'actionable-status/v1'},**{k:string for k in ['project_id','task_id','task_status','phase','authority']},'status_command_succeeded':{'const':True},'task_accepted':{'type':'boolean'},'installation_ref':nullable,'installation':{'type':['object','null']},'blocker':nullable,'known_effects':obj({'completed_operations':strings,'receipt_refs':strings}),'unknown_effects':strings,'preserved_work':obj({'plan_hash':nullable,'authorization_ref':nullable,'snapshot_inventory_preserved':{'type':'boolean'},'checkpoint_refs':strings}),'next_safe_action':action,'usage':{'type':'object'}}
schema={'$schema':'https://json-schema.org/draft/2020-12/schema','$id':'https://mark2.local/contracts/actionable-status/v1',**obj(props)}
(src/'resources/schemas/actionable-status.v1.json').write_text(json.dumps(schema,indent=2)+'\n')
p=src.parents[1]/'docs/troubleshooting.md';p.write_text(p.read_text()+'''

## Task-specific actionable status (external M0 maintenance)

`mark2 status --project PROJECT --task TASK` returns `actionable-status/v1`.
The legacy status list remains available and includes per-task diagnostics.
A successful status command means the diagnostic read succeeded; inspect
`task_accepted` and the preserved task status separately.

`next_safe_action` contains a pinned read-only argv, an exact artifact/operator
requirement, or explicit `NONE`. Unknown operations always require evidence
inspection, never blind inference retry. Cancellation, lease ownership, finite
budget, installation identity, checkpoint freshness and original-intent
alignment remain authoritative. A checkpoint action lists preflight requirements;
it does not promise that continuation is currently eligible. Missing Docker,
route, oracle, context or alignment evidence produces a distinct blocker when
observed by the CLI. Later status derives only durable/current records, not a
forgotten historical error.

`usage` covers the whole task episode, including rejected and uncertain provider
attempts. `known_partial_totals` and category coverage distinguish known counts
from exact totals. Cached input and reasoning output are not added a second time.
Byte/token estimates, reported tokens, observed cash, estimated credits, included
allowance and externally attributed host observations remain distinct. Metering
cannot reconcile execution, refund uncertain exposure or authorize replay.

Old tasks retain their exact installation pins. Restore the original immutable
installation if its bytes are missing; do not rehash a modified installation.
New externally maintained candidates require their own qualification and promotion
decisions. These maintenance checks are not Mark 2 acceptance or live qualification.
''')
