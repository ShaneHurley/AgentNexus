"""Source-bound parser reuse is equivalent navigation evidence, never authority."""
import copy
import json
import os
import pytest
from mark2.project import inventory,repository_map
from mark2.context import fresh_context,compile_packet
from mark2.state import Store
from mark2.errors import Mark2Error
import mark2.symbols as symbols
from .conftest import prepared
from .test_dispatch import route,worker_packet


def python_file(project,name='module.py',text='def first(): return 1\n'):
 path=project/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(text)
 return path


def semantic(value):return {key:item for key,item in value.items() if key!='cache_metrics'}


def test_cold_warm_and_disabled_maps_are_semantically_equal(project,monkeypatch):
 python_file(project);store=Store(project);calls=[];parse=symbols.ast.parse
 def tracked(source,*args,**kwargs):
  if source.startswith("def first("):calls.append(source)
  return parse(source,*args,**kwargs)
 monkeypatch.setattr(symbols.ast,'parse',tracked)
 cold=repository_map(project,store=store,relevant_paths=['module.py'])
 warm=repository_map(project,store=store,relevant_paths=['module.py'])
 disabled=repository_map(project,store=store,relevant_paths=['module.py'],use_cache=False)
 assert semantic(cold)==semantic(warm)==semantic(disabled)
 assert len(calls)==2 and cold['cache_metrics']['parser_invocations']==1
 assert warm['cache_metrics']['parser_cache_hits']==1 and warm['cache_metrics']['parser_invocations']==0
 assert disabled['cache_metrics']['parser_invocations']==1 and not disabled['cache_metrics']['cache_enabled']


def test_same_size_same_mtime_edit_invalidates_and_rename_reuses(project):
 path=python_file(project);store=Store(project);first=repository_map(project,store=store);stamp=path.stat()
 path.write_text('def other(): return 1\n');os.utime(path,ns=(stamp.st_atime_ns,stamp.st_mtime_ns))
 changed=repository_map(project,store=store)
 assert changed['source_hash']!=first['source_hash'] and changed['cache_metrics']['parser_invocations']==1
 assert next(row for row in changed['entries'] if row['path']=='module.py')['symbols'][0]['name']=='other'
 path.rename(project/'renamed.py');renamed=repository_map(project,store=store)
 assert renamed['cache_metrics']['parser_cache_hits']==1 and renamed['cache_metrics']['parser_invocations']==0
 row=next(row for row in renamed['entries'] if row['path']=='renamed.py');assert row['symbols'][0]['name']=='other'
 assert 'module.py' not in json.dumps(renamed)


def test_parser_configuration_changes_invalidate_cache(project,monkeypatch):
 python_file(project);store=Store(project);original=repository_map(project,store=store)
 monkeypatch.setitem(symbols.PARSER_SPEC,'python','9.99')
 changed=repository_map(project,store=store)
 assert changed['parser_spec_hash']!=original['parser_spec_hash'] and changed['cache_metrics']['parser_invocations']==1


def test_corrupt_cache_rebuilds_without_changing_evidence(project):
 python_file(project);store=Store(project);first=repository_map(project,store=store)
 path=next((project/'.mark2/cache/parsed-symbols').glob('*.json'));path.write_text('{broken')
 rebuilt=repository_map(project,store=store)
 assert semantic(rebuilt)==semantic(first) and rebuilt['cache_metrics']['parser_invocations']==1
 assert repository_map(project,store=store)['cache_metrics']['parser_cache_hits']==1


def test_symlink_cache_entry_is_ignored_without_touching_target(project,tmp_path):
 python_file(project);store=Store(project);first=repository_map(project,store=store)
 path=next((project/'.mark2/cache/parsed-symbols').glob('*.json'));outside=tmp_path/'outside.txt';outside.write_text('preserve')
 path.unlink();path.symlink_to(outside)
 result=repository_map(project,store=store)
 assert semantic(result)==semantic(first) and result['cache_metrics']['parser_invocations']==1
 assert path.is_symlink() and outside.read_text()=='preserve'


def test_relevance_beats_hundreds_of_lexical_distractors(project):
 for number in range(220):(project/('a'+str(number).zfill(3)+'.txt')).write_text('distractor')
 python_file(project,'z_target.py','def target(): return 1\n')
 hinted=repository_map(project,max_files=1,relevant_paths=['z_target.py'])
 queried=repository_map(project,max_files=1,query='target')
 assert hinted['entries'][0]['path']==queried['entries'][0]['path']=='z_target.py'
 assert hinted['omitted_files']==222 and hinted['relevant_paths_selected']==1
 assert hinted['source_hash']==queried['source_hash'] and hinted['selection_hash']!=queried['selection_hash']


def test_new_denial_filters_cached_symbols_before_cache_lookup(project,monkeypatch):
 python_file(project,'private.py','def PRIVATE_SYMBOL(): return 1\n');store=Store(project)
 repository_map(project,store=store)
 path=project/'.mark2/policies.json';policy=json.loads(path.read_text());policy['deny_paths']=['private.py'];path.write_text(json.dumps(policy))
 monkeypatch.setattr(symbols.SymbolCache,'get',lambda *args:pytest.fail('denied source reached parser cache'))
 result=repository_map(project,store=store,query='private',relevant_paths=['private.py'])
 assert 'private.py' not in json.dumps(result) and 'PRIVATE_SYMBOL' not in json.dumps(result)
 assert repository_map(project)['cache_metrics']['parser_invocations']==0


@pytest.mark.parametrize('new_text',['def later(): return 2\n','x=1\n'+'#'*210000])
def test_changed_selected_bytes_never_reuse_observed_identity(project,new_text,monkeypatch):
 path=python_file(project);store=Store(project);observed=inventory(project);repository_map(project,store=store)
 path.write_text(new_text)
 monkeypatch.setattr(symbols.SymbolCache,'get',lambda *args:pytest.fail('source hash mismatch reached cached symbols'))
 with pytest.raises(Mark2Error) as error:repository_map(project,store=store,observed=observed)
 assert error.value.code=='MAP_SOURCE_CHANGED'


@pytest.mark.parametrize('source',[b'not valid Python !!!',b'def '+b'x'*100+b'(:',b'x=' + b'['*2000+b'0'+b']'*2000,b'# coding: latin-1\nx="\xff"'])
def test_unparsed_sources_remain_explicit_and_cache_equivalent(project,source):
 (project/'module.py').write_bytes(source);store=Store(project)
 first=repository_map(project,store=store);second=repository_map(project,store=store)
 row=next(row for row in first['entries'] if row['path']=='module.py')
 assert row['symbols_status']=='unparsed' and row['symbols']==[]
 assert semantic(first)==semantic(second) and second['cache_metrics']['parser_cache_hits']==1


def test_fresh_context_reuses_one_observed_inventory(project,monkeypatch):
 import mark2.project as project_module
 python_file(project);store=Store(project);calls=[];real=project_module.inventory
 def tracked(root,*args,**kwargs):calls.append(root);return real(root,*args,**kwargs)
 monkeypatch.setattr(project_module,'inventory',tracked)
 value=fresh_context(store,query='module',relevant_paths=['module.py'])
 assert len(calls)==1 and value['repository_map']['cache_metrics']['inventory_reused']


def test_worker_navigation_is_granted_and_cache_state_does_not_change_packet_hash(project):
 python_file(project,'visible.py','def visible(): return 1\n');python_file(project,'outside.py','def OUTSIDE_GRANT(): return 2\n')
 store,runtime,started,plan=prepared(project);plan['checks'][0]['required_inputs'].append('visible.py')
 pin=runtime.submit_plan(plan)['plan_hash'];runtime.authorize(started['task_id'],pin,source='worker navigation fixture',execution_mode='local')
 packet=worker_packet(store,started,plan,route('implementer'))
 with store.connect() as db:grants={row['key'].split(':',1)[1]:json.loads(row['value']) for row in db.execute("SELECT key,value FROM metadata WHERE key LIKE 'reference-grant:%'")}
 first=compile_packet(store,packet,grants);second=compile_packet(store,packet,grants)
 assert first['packet_hash']==second['packet_hash']
 navigation=first['protected']['repository_map']
 assert 'cache_metrics' not in navigation and {row['path'] for row in navigation['entries']}=={'value.txt','visible.py'}
 assert 'OUTSIDE_GRANT' not in json.dumps(navigation)


def test_bounded_map_omits_symbol_detail_without_losing_navigation_identity(project):
 python_file(project,'large_names.py','\n'.join('def '+('name'+str(i)+'x'*100)+'(): pass' for i in range(10)))
 value=repository_map(project,max_files=1,max_characters=320,relevant_paths=['large_names.py'])
 assert value['entry_characters']<=320 and value['entries'][0]['path']=='large_names.py'
 assert value['entries'][0]['symbols_status']=='symbol_detail_exceeds_map_budget'
 assert value['entries'][0]['omitted_symbols']==10 and value['omitted_files']==2


def test_cache_eviction_and_external_clear_reclaim_orphan_indexes(project,monkeypatch):
 import shutil
 python_file(project);store=Store(project);monkeypatch.setattr(symbols,'CACHE_LIMIT',2)
 for number in range(3):
  (project/'module.py').write_text('def version'+str(number)+'(): return 1\n')
  repository_map(project,store=store)
 with store.connect() as db:assert db.execute("SELECT count(*) FROM metadata WHERE key LIKE 'parser-cache:%'").fetchone()[0]==2
 shutil.rmtree(project/'.mark2/cache/parsed-symbols')
 (project/'module.py').write_text('def recovered(): return 1\n')
 value=repository_map(project,store=store)
 assert value['cache_metrics']['parser_invocations']==1
 with store.connect() as db:assert db.execute("SELECT count(*) FROM metadata WHERE key LIKE 'parser-cache:%'").fetchone()[0]==1
 assert len(list((project/'.mark2/cache/parsed-symbols').glob('*.json')))==1


def test_cache_index_failure_preserves_computed_navigation(project,monkeypatch):
 import sqlite3
 from contextlib import contextmanager
 python_file(project);store=Store(project);expected=repository_map(project,use_cache=False)
 @contextmanager
 def fail():raise sqlite3.OperationalError('synthetic optional cache failure');yield
 monkeypatch.setattr(store,'transaction',fail)
 value=repository_map(project,store=store)
 assert semantic(value)==semantic(expected) and value['cache_metrics']['parser_cache_writes']==0


def test_unsupported_link_targets_never_enter_host_or_worker_navigation(project,tmp_path):
 target=tmp_path/'PRIVATE_ABSOLUTE_TARGET.py';target.write_text('def private_target(): return 1\n')
 (project/'linked.py').symlink_to(target)
 host=repository_map(project,store=Store(project))
 assert str(target) not in json.dumps(host) and host['unsupported_inputs_omitted']==1
 store,runtime,started,plan=prepared(project);plan['checks'][0]['required_inputs'].append('linked.py')
 pin=runtime.submit_plan(plan)['plan_hash'];runtime.authorize(started['task_id'],pin,source='unsupported input negative',execution_mode='local')
 packet=worker_packet(store,started,plan,route('implementer'))
 with store.connect() as db:grants={row['key'].split(':',1)[1]:json.loads(row['value']) for row in db.execute("SELECT key,value FROM metadata WHERE key LIKE 'reference-grant:%'")}
 with pytest.raises(Mark2Error) as error:compile_packet(store,packet,grants)
 assert error.value.code=='SNAPSHOT_INPUT'


def test_selected_unsupported_hardlink_identity_is_omitted(project,tmp_path):
 external=tmp_path/'external.txt';external.write_text('outside content')
 os.link(external,project/'linked.txt')
 value=repository_map(project)
 assert 'linked.txt' not in {row['path'] for row in value['entries']}
 assert value['unsupported_inputs_omitted']==1


def test_optional_navigation_cannot_displace_protected_context(project,monkeypatch):
 from mark2.util import canonical
 store,runtime,started,plan=prepared(project)
 pin=runtime.submit_plan(plan)['plan_hash'];runtime.authorize(started['task_id'],pin,source='protected context fixture',execution_mode='local')
 packet=worker_packet(store,started,plan,route('implementer'))
 with store.connect() as db:grants={row['key'].split(':',1)[1]:json.loads(row['value']) for row in db.execute("SELECT key,value FROM metadata WHERE key LIKE 'reference-grant:%'")}
 full=compile_packet(store,packet,grants)
 essential={key:copy.deepcopy(full[key]) for key in ['packet','protected','reference_access','navigation_status']}
 essential['protected'].pop('repository_map');essential['navigation_status']='omitted_for_protected_context_budget'
 bound=len(canonical(essential).encode())
 monkeypatch.setattr(symbols,'repository_map',lambda *args,**kwargs:pytest.fail('optional preprocessing ran without context room'))
 reduced=compile_packet(store,packet,grants,max_bytes=bound)
 assert reduced['navigation_status']=='omitted_for_protected_context_budget'
 assert reduced['protected']==essential['protected'] and reduced['reference_access']==full['reference_access']
 assert 'repository_map' not in reduced['protected']
 with pytest.raises(Mark2Error) as error:compile_packet(store,packet,grants,max_bytes=bound-1)
 assert error.value.code=='PROTECTED_CONTEXT_OVERFLOW'
