from pathlib import Path
import tempfile,shutil,sys,json
root=Path('/Users/shurley/Documents/AgentNexus');site=root/'mark 2/dist/m0-external-maintenance-20261105/candidate-2/venv/lib/python3.10/site-packages'
sys.path.insert(0,str(site))
import mark2,pytest
assert Path(mark2.__file__).resolve().is_relative_to(site.resolve())
from mark2.installations import current_installation
print(json.dumps({'imported_package':mark2.__file__,'installation':current_installation(),'live_inference':False}))
with tempfile.TemporaryDirectory(prefix='m0-installed-semantics-') as temp:
 stage=Path(temp);shutil.copytree(root/'mark 2/tests',stage/'tests',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
 sys.path.insert(1,str(stage))
 result=pytest.main(['-c','/dev/null','--import-mode=importlib','-q','--lane','offline','--junitxml='+str(root/'docs/research/mark2-review-2026-11-04/m0-maintenance-2026-11-05/final-installed-semantics.xml'),*[str(stage/'tests'/name) for name in ['test_risk_classification.py','test_usage_accounting.py','test_actionable_status.py']]])
 assert Path(mark2.__file__).resolve().is_relative_to(site.resolve())
 raise SystemExit(result)
