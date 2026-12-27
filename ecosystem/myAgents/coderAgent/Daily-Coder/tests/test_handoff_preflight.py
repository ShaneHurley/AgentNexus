"""Essential references fail before the provider, using actual saved-read checks."""
from types import SimpleNamespace
import pytest
from agent_core.contracts import ContractDenied
from daily_coder.handoff import preflight_receipts,essential_receipts
from daily_coder.util import sha256_text


def test_missing_reference_blocks_once_before_gateway():
    plan={'essential_receipts':[{'operation_id':'missing','result_sha256':'0'*64}]}
    state=SimpleNamespace(tool_operation=lambda key:None)
    with pytest.raises(ContractDenied,match='unavailable before inference'):
        preflight_receipts(plan,state,None,'run','implementer')


def test_wrong_hash_and_denied_recipient_fail_closed():
    operation={'run_id':'run','state':'completed','result':'{"evidence":true}'}
    grants=[]
    state=SimpleNamespace(tool_operation=lambda key:operation,grant_receipt=lambda *args:grants.append(args))
    plan={'essential_receipts':[{'operation_id':'receipt','result_sha256':'0'*64}]}
    with pytest.raises(ContractDenied,match='hash changed'):preflight_receipts(plan,state,None,'run','implementer')
    assert not grants
    plan['essential_receipts'][0]['result_sha256']=sha256_text(operation['result'])
    def deny(*args):raise PermissionError('scope denied')
    with pytest.raises(ContractDenied,match='unreadable'):preflight_receipts(plan,state,SimpleNamespace(_expand_receipt=deny),'run','implementer')
    assert grants[-1][-1]==sha256_text(operation['result'])


def test_explicit_refs_validate_real_recipient_path_without_replay():
    operation={'run_id':'run','state':'completed','result':'{}'};observed=[]
    state=SimpleNamespace(tool_operation=lambda key:operation,grant_receipt=lambda *args:None)
    gateway=SimpleNamespace(_expand_receipt=lambda *args:observed.append(args))
    assert preflight_receipts({'summary':'expand operation_ref:receipt-1'},state,gateway,'run','implementer')==['receipt-1']
    assert observed[0][2]=={'operation_ref':'receipt-1','offset':0,'limit':1}
    with pytest.raises(ContractDenied):essential_receipts({'essential_receipts':[{'operation_id':str(i),'result_sha256':'0'*64} for i in range(41)]})
