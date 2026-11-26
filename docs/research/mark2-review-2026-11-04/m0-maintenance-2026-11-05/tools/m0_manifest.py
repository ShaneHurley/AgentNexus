from pathlib import Path
import json,hashlib,xml.etree.ElementTree as ET,re,datetime,runpy
root=Path('/Users/shurley/Documents/AgentNexus');out=root/'docs/research/mark2-review-2026-11-04/m0-maintenance-2026-11-05';bundle=root/'mark 2/dist/m0-external-maintenance-20261105/candidate-2'
checks=[]
for p in sorted(out.glob('final-*.json')):
 if p.name in {'final-source-files.json'}:continue
 try:d=json.loads(p.read_text())
 except ValueError:continue
 if not isinstance(d,dict) or 'command_argv' not in d:continue
 item={'label':p.stem,**d,'metadata_file':str(p.relative_to(root))};xml=p.with_suffix('.xml')
 if xml.exists():
  x=ET.parse(xml).getroot();suites=[x] if x.tag=='testsuite' else list(x.iter('testsuite'))
  item['junit']={'path':str(xml.relative_to(root)),**{key:sum(int(s.get(key,0)) for s in suites) for key in ['tests','failures','errors','skipped']}}
 log=Path(d['log']).read_text();counts=re.search(r'Mark 2 lane=(\w+) collected=(\d+) selected=(\d+) excluded=(\d+)',log)
 if counts:item['collection']={'lane':counts[1],'collected':int(counts[2]),'selected':int(counts[3]),'excluded':int(counts[4])}
 item['expected_blocked_negative_control']=p.stem in {'final-missing-image','final-missing-bundle'}
 checks.append(item)
files={}
for p in sorted((bundle/'artifacts').glob('*')):
 if p.is_file():files[str(p.relative_to(root))]={'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':p.stat().st_size}
value={'assurance':'externally maintained/tested','mark2_acceptance_claim':False,'live_qualification_claim':False,'native_gateway_receipts_claim':False,'created_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'baseline':{'head':'cd4d44a9e22d863e1ddae4e756f28142b6b019cd','branch':'main','manifest':'baseline.json','preserved_bytes':'baseline-files/'},'source_tree_hash':runpy.run_path(str(root/'mark 2/scripts/source_tree_hash.py'))['source_tree_hash'](root/'mark 2'),'source_file_manifest':'final-source-files.json','changed_files':'changed-files.json','changed_functions':'changed-functions.json','actual_diff':'actual-m0.diff','installation':json.loads((bundle/'installation.json').read_text()),'artifacts':files,'checks':checks,'environment':'environment.json','preservation':'preservation-final.json','independent_review':{'requested_model':'gpt-6.1-sol','effort':'high','identity_status':'requested_only','verdict':'REVISE','record':'REVIEW.md','correction_waves':1,'disposition':'Named defects corrected and targeted/final checks passed; original verdict retained; no invented second PASS'},'independent_alignment_record':'ALIGNMENT.md','usage':{'live_mark2_candidate_inference_calls':0,'api_inference_calls':0,'credit_purchases':0,'host_tokens':None,'host_credits':None,'included_allowance_consumption':None,'runtime_tests':'simulated provider usage; actual Docker/process effects','cash_policy_is_invoice':False},'qualification_proposal':'QUALIFICATION_PROPOSAL.md','m1_handoff_preparation':'M1_HANDOFF.md','remaining_gates':['separate current-configuration transport/context/account evidence and bounded live quality evaluation','separate production promotion decision','remote CI execution','public-release licensing','held-out general coding/product evidence','host usage measurement unavailable']}
(out/'release-evidence.json').write_text(json.dumps(value,indent=2,sort_keys=True));print(json.dumps({'checks':len(checks),'artifacts':files,'source':value['source_tree_hash']}))
