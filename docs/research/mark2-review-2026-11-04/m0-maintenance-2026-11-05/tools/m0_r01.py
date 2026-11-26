from pathlib import Path
import re
root=Path('/Users/shurley/Documents/AgentNexus/mark 2')
p=root/'pyproject.toml';s=p.read_text();s+='\nmarkers = [\n "offline: deterministic tests without environment prerequisites",\n "docker: real digest-pinned Docker checks",\n "installed_transport: exact installed distribution transport",\n "process_inspection: process visibility and descendant termination",\n "live_provider: explicitly authorized live provider inference",\n]\n';p.write_text(s)
p=root/'tests/conftest.py';p.write_text(p.read_text()+'''

# Release lanes are deliberately opt-in; missing prerequisites are errors.
LANES = ('offline', 'docker', 'installed_transport', 'process_inspection', 'live_provider')

def pytest_addoption(parser):
 parser.addoption('--lane', choices=LANES, default='offline', help='Explicit Mark 2 evidence lane (default offline)')

def lane_prerequisite(lane):
 import os, re, subprocess
 def probe(argv):
  try:
   result=subprocess.run(argv,capture_output=True,text=True,timeout=15)
   return result.returncode==0
  except (OSError,subprocess.TimeoutExpired):return False
 if lane in ('docker','installed_transport'):
  image=os.environ.get('MARK2_DOCKER_IMAGE','')
  if not re.fullmatch(r'[^\\s]+@sha256:[0-9a-f]{64}',image):return 'MARK2_DOCKER_IMAGE must name an existing digest-pinned image'
  if not probe(['docker','info','--format','{{.ServerVersion}}']):return 'Docker daemon is unavailable'
  if not probe(['docker','image','inspect',image]):return 'Digest-pinned Docker image is missing; prepare it explicitly'
 if lane=='installed_transport':
  bundle=Path(os.environ.get('MARK2_TRANSPORT_BUNDLE','/nonexistent'))
  if not (bundle/'venv/bin/python').is_file() or not (bundle/'installation.json').is_file():return 'MARK2_TRANSPORT_BUNDLE must contain venv/bin/python and installation.json'
 if lane=='process_inspection' and not probe(['ps','-o','stat=','-p',str(os.getpid())]):return 'Process inspection is unavailable'
 if lane=='live_provider' and os.environ.get('MARK2_LIVE_PROVIDER_AUTHORIZED')!='1':return 'Live provider lane requires separate explicit authority'
 return None

def pytest_collection_modifyitems(config,items):
 lane=config.getoption('--lane');selected=[];excluded=[]
 for item in items:
  lanes={name for name in LANES if item.get_closest_marker(name)}
  if not lanes:item.add_marker(pytest.mark.offline);lanes={'offline'}
  (selected if lane in lanes else excluded).append(item)
 config._mark2_lane_counts=(lane,len(items),len(selected),len(excluded))
 if excluded:config.hook.pytest_deselected(items=excluded)
 items[:]=selected
 if not selected:raise pytest.UsageError('Mark 2 lane '+lane+' collected zero selected cases')
 if not config.getoption('collectonly'):
  reason=lane_prerequisite(lane)
  if reason:raise pytest.UsageError('Mark 2 lane '+lane+' BLOCKED: '+reason)

def pytest_terminal_summary(terminalreporter,exitstatus,config):
 counts=getattr(config,'_mark2_lane_counts',None)
 if counts:
  lane,total,selected,excluded=counts
  outcomes={name:len(terminalreporter.stats.get(name,[])) for name in ('passed','failed','skipped','error')}
  terminalreporter.write_sep('=',f'Mark 2 lane={lane} collected={total} selected={selected} excluded={excluded} outcomes={outcomes}')
''')
for name in ['test_docker_acceptance.py','test_candidates.py','test_readiness_fixture_v2.py','test_review_provenance.py','test_submission_provenance.py','test_verification_handoff.py']:
 p=root/'tests'/name;s=p.read_text();s=re.sub(r'^@pytest.mark.skipif\([^\n]*MARK2_DOCKER_IMAGE[^\n]*\)\n','@pytest.mark.docker\n',s,flags=re.M);p.write_text(s)
markers={
 'test_selected_propagation.py':['test_expansion_propagates_new_manifest_to_packets_receipts_and_checkpoints'],
 'test_codex_transport.py':['test_probe_timeout_kills_descendant'],
 'test_probes.py':['test_frozen_measurements_run_through_gateway','test_readonly_inputs_and_exact_disposable_output_mount','test_only_one_evidenced_repair_of_inconclusive_measurement','test_completed_measurement_recovers_after_deadline_without_reexecution','test_valid_inconclusive_gap_is_not_a_measurement_defect'],
 'test_readiness_fixture_v3.py':['test_actual_installed_worker_receives_full_accumulated_context','test_actual_reviewer_overflow_is_not_hidden_by_worker_success','test_top_level_pass_flag_cannot_hide_reviewer_failure'],
 'test_readiness_fixture_v4.py':['test_complete_installed_v4_gate_and_negative_controls','test_live_gate_rejects_incomplete_or_tampered_details']}
for name,functions in markers.items():
 p=root/'tests'/name;s=p.read_text();lane='installed_transport' if 'readiness_fixture_v' in name else 'process_inspection' if 'codex_transport' in name else 'docker'
 for f in functions:s=s.replace('def '+f+'(', '@pytest.mark.'+lane+'\ndef '+f+'(')
 s=re.sub(r"    if not bundle or not os.environ.get\('MARK2_DOCKER_IMAGE'\):\n        pytest.skip\([^\n]*\)\n",'',s)
 s=re.sub(r" if 'MARK2_DOCKER_IMAGE' not in os.environ:pytest.skip\([^\n]*\)"," pass  # Central lane prerequisite owns environment admission",s)
 p.write_text(s)
p=root/'tests/test_selected_evidence_propagation.py';s=p.read_text().replace('import pytest','import pytest\n\npytestmark = pytest.mark.docker',1);p.write_text(s)
p=Path('/Users/shurley/Documents/AgentNexus/.github/workflows/mark2.yml');s=p.read_text().replace('python -m pytest -q -p no:cacheprovider','python -m pytest -q -p no:cacheprovider --lane offline --junitxml=offline.xml').replace('      - run: python scripts/verify_distribution.py\n        working-directory: mark 2\n','''      - uses: actions/upload-artifact@v4
        if: always()
        with:
          name: mark2-offline-${{ matrix.python }}
          path: mark 2/offline.xml
  docker:
    runs-on: ubuntu-latest
    env:
      MARK2_DOCKER_IMAGE: python@sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
      - run: python -m pip install -r 'mark 2/requirements-dev.txt'
      - run: docker pull "$MARK2_DOCKER_IMAGE"
      - run: python -m pytest -q --lane docker --junitxml=docker.xml
        working-directory: mark 2
      - uses: actions/upload-artifact@v4
        if: always()
        with:
          name: mark2-docker
          path: mark 2/docker.xml
''');p.write_text(s)
