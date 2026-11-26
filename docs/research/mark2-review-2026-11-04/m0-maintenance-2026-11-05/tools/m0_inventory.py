from pathlib import Path
import os,json,sqlite3,hashlib,subprocess,sys
root=Path('/Users/shurley/Documents/AgentNexus');out=root/'docs/research/mark2-review-2026-11-04/m0-maintenance-2026-11-05';records=[]
for directory,dirs,files in os.walk(root):
 dirs[:]=[d for d in dirs if d not in {'.git','.venv','venv','node_modules','__pycache__','baseline-files','build'}]
 if 'state.sqlite3' not in files or Path(directory).name!='.mark2':continue
 p=Path(directory)/'state.sqlite3'
 try:
  db=sqlite3.connect(p.as_uri()+'?mode=ro&immutable=1',uri=True);db.row_factory=sqlite3.Row
  rows=[dict(r) for r in db.execute('SELECT id,status,revision,epoch,remaining,deadline,body FROM tasks')];db.close()
  for row in rows:
   body=json.loads(row.pop('body'));row['installation_ref']=body.get('installation_ref');row['cancel_requested']=body.get('cancel_requested',False)
  records.append({'path':str(p.relative_to(root)),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'tasks':rows})
 except Exception as e:records.append({'path':str(p.relative_to(root)),'error':type(e).__name__})
value={'scope':'Read-only local checkout inventory; historical fixture tasks remain historical, no task initialized or resumed','databases':records,'staged_diff_stat':subprocess.check_output(['git','diff','--cached','--stat'],cwd=root).decode(),'executable':str(Path(sys.executable).resolve())}
(out/'task-inventory.json').write_text(json.dumps(value,indent=2));print(json.dumps({'databases':len(records),'tasks':sum(len(r.get('tasks',[])) for r in records),'staged_diff_stat':value['staged_diff_stat']}))
