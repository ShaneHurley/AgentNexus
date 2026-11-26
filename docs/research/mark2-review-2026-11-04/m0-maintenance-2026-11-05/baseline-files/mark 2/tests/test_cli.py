import json
from mark2.cli import main


def test_stdlib_inspect_preview_apply_and_status_cli(tmp_path,capsys):
 root=tmp_path/'cli repo Ω';root.mkdir()
 assert main(['inspect','--project',str(root),'--json'])==0
 assert json.loads(capsys.readouterr().out)['initialized'] is False
 assert main(['init','--project',str(root),'--host','generic','--preview'])==0
 tx=json.loads(capsys.readouterr().out)
 assert main(['init','--project',str(root),'--apply-transaction',tx['transaction_id'],'--expected-hash',tx['expected_hash']])==0
 assert json.loads(capsys.readouterr().out)['status']=='INITIALIZED'
 assert main(['activate','--project',str(root),'--scope','chat'])==3
 assert json.loads(capsys.readouterr().out)['error']['code']=='ACTIVATION_SCOPE'
 assert main(['activate','--project',str(root),'--scope','chat','--scope-id','chat-1'])==0
 capsys.readouterr()
 assert main(['start','--project',str(root),'--objective','Fix the fixture','--criterion','Expected output'])==0
 task=json.loads(capsys.readouterr().out)
 assert task['route']['selected_workflow']=='compact'
 assert main(['status','--project',str(root),'--json'])==0
 assert json.loads(capsys.readouterr().out)['tasks'][0]['id']==task['task_id']


def test_inspect_and_preview_use_only_stdlib_in_a_clean_python_process(tmp_path):
 import subprocess,sys
 from pathlib import Path
 root=tmp_path/'no dependencies Ω';root.mkdir()
 (root/'pyproject.toml').write_text('[project]\nname="stdlib-fixture"\nversion="0.0.0"\n')
 marker=root/'should-not-execute'
 (root/'package.json').write_text(json.dumps({'scripts':{'check':'node tests.js','postinstall':'touch '+str(marker),'x'*101:'oversized selector must not enter the profile'}}))
 bootstrap=Path(__file__).resolve().parents[1]/'bootstrap.py'
 for command in (['inspect'],['init','--preview']):
  result=subprocess.run([sys.executable,'-I','-S','-B',str(bootstrap),*command,'--project',str(root)],capture_output=True,text=True,check=True)
  value=json.loads(result.stdout)
  if command==['inspect']:
   assert value['initialized'] is False and value['profile']['languages']==['Python','JavaScript/TypeScript']
   assert all(len(ref) <= 100 for ref in value['profile']['command_refs'])
  else:assert value['transaction']['schema']=='setup-transaction/v1'
 assert not marker.exists() and not (root/'.mark2').exists()
