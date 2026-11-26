from pathlib import Path
import subprocess,sys,importlib.metadata as md,shutil,json,hashlib
root=Path('/Users/shurley/Documents/AgentNexus');bundle=root/'mark 2/dist/m0-external-maintenance-20261105/candidate-1';venv=bundle/'venv'
subprocess.run([sys.executable,'-m','venv','--without-pip',str(venv)],check=True)
site=venv/'lib/python3.10/site-packages';site.mkdir(parents=True,exist_ok=True)
wheel=next((bundle/'artifacts').glob('*.whl'))
subprocess.run([sys.executable,'-m','pip','install','--no-index','--no-deps','--target',str(site),str(wheel)],check=True)
names=['jsonschema','attrs','jsonschema-specifications','referencing','rpds-py','typing_extensions']
for name in names:
 d=md.distribution(name)
 for rel in d.files:
  source=Path(d.locate_file(rel));dest=site/str(rel)
  if '..' in rel.parts or not source.is_file() or source.suffix=='.pyc':continue
  dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,dest)
code='import json,sys;from mark2.installations import current_installation;from mark2.resources import validate_resources;print(json.dumps({"installation":current_installation(),"resources":validate_resources(),"python":sys.version}))'
data=json.loads(subprocess.check_output([str(venv/'bin/python'),'-I','-c',code],cwd='/tmp'))
data.update(wheel=str(wheel),wheel_sha256=hashlib.sha256(wheel.read_bytes()).hexdigest(),dependencies={n:md.version(n) for n in names},live_inference=False,assurance='externally maintained/tested; qualification pending')
(bundle/'installation.json').write_text(json.dumps(data,indent=2));print(json.dumps(data,indent=2))
