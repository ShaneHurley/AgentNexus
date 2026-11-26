from types import SimpleNamespace
from agent_core.readiness import budget_readiness
from daily_coder.budget import BudgetManager

class State:
    def spend(self,day):return {'tokens':600000,'est_usd':0}


def test_readiness_uses_budget_manager_and_separates_unlimited_mode():
    config={'profiles':{'XS':{'total_tokens':90000,'max_calls':10}},'thresholds':{'reserve_fraction':.1}}
    manager=BudgetManager(config,State(),limits={'max_tokens_per_run':50000,'max_tokens_per_day':500000})
    engine=SimpleNamespace(budget=manager,state=manager.state,config={'max_tool_turns':6,'acceptance':{'max_repair_cycles':2}})
    row={'run_id':'preview','limit_tokens':50000,'snapshot':{}}
    report=budget_readiness(engine,row,'XS')
    assert report['usable_tokens']==manager.usable_tokens('XS')==50000
    assert report['daily_tokens_remaining']==0 and not report['ready_for_reservation']
    row['snapshot']['budget_policy']='unlimited_subscription_v1'
    row['limit_tokens']=10**12
    manager.config['profiles']['XS'].update(total_tokens=10**12,max_calls=10**9)
    manager.config['thresholds']['reserve_fraction']=0
    manager.limits={'max_tokens_per_run':10**12}
    report=budget_readiness(engine,row,'XS')
    assert report['usable_tokens']==10**12 and report['daily_token_limit'] is None
    assert report['ready_for_reservation'] and report['max_tool_rounds']==6
    assert report['next_call_reservation'] is None


def test_existing_run_inspection_compares_current_source_to_saved_pin(tmp_path):
    import pytest
    from agent_core.sessions import SessionStore
    from agent_core.readiness import check_execution_pins
    store=SessionStore(tmp_path/'sessions.sqlite')
    session=store.new_session('test',str(tmp_path),'default')
    row=store.create_run(session['session_id'],'daily-coder','request',tmp_path,{'source':'original'},'registry',
                         limit_tokens=1000,limit_usd=1,live=False)
    supervisor=SimpleNamespace(store=store,_current=lambda row:({'source':'original'},'registry'))
    assert check_execution_pins(supervisor,row)['run_id']==row['run_id']
    supervisor._current=lambda row:({'source':'changed'},'registry')
    with pytest.raises(ValueError,match='configuration changed'):
        check_execution_pins(supervisor,row)


def test_resume_readiness_checks_the_actual_hash_bound_decision(tmp_path):
    from daily_coder.state_store import StateStore
    from agent_core.readiness import approved_for_resume
    state=StateStore(tmp_path/'state.sqlite')
    state.create('run','request',str(tmp_path),'configuration','create')
    state.prepare_plan_approval('run','first')
    assert not approved_for_resume(state,'run')
    state.decide_approval('run','plan','first','approved','test-fixture')
    assert approved_for_resume(state,'run')
    state.prepare_plan_approval('run','changed')
    assert not approved_for_resume(state,'run')
