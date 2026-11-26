import importlib.util
from pathlib import Path


def test_real_behavior_negative_control_and_project_isolation(tmp_path):
 path=Path(__file__).resolve().parents[1]/'scripts/smoke_change.py'
 spec=importlib.util.spec_from_file_location('mark2_smoke_fixture',path)
 module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
 first=module.run(tmp_path/'one'/'same-name')
 second=module.run(tmp_path/'two'/'same-name')
 assert first['status']==second['status']=='ACCEPTED'
 assert first['project_id']!=second['project_id']
 assert first['negative_control']!=first['positive_check']
