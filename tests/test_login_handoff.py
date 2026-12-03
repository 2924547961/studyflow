import asyncio
import requests
from unittest.mock import Mock
import pytest
from chaoxing_learning_mcp.client import AccountSession, PlatformVerificationRequired
from chaoxing_learning_mcp.session_handoff import snapshot,restore

@pytest.fixture(autouse=True)
def no_real_leases(monkeypatch):
    from chaoxing_learning_mcp import account_lease
    monkeypatch.setattr(account_lease,'available',lambda user:True)

def test_parent_session_transferred_without_second_login():
    parent=AccountSession('a','user','fixture');parent.logged_in=True
    parent.session.cookies.set('fixture','cookie-fixture',domain='.chaoxing.com',path='/')
    child=AccountSession('a','user','fixture')
    restore(child,snapshot(parent))
    assert child.logged_in and child.session.cookies.get('fixture')=='cookie-fixture'
    assert child is not parent

def test_verification_latch_blocks_handoff_in_both_directions():
    verified = AccountSession('a','user','fixture')
    verified.logged_in = True
    verified.session.cookies.set('fixture','cookie-fixture',domain='.chaoxing.com')
    gated = AccountSession('a','user','fixture')
    gated.logged_in = gated.verification_required = True
    with pytest.raises(PlatformVerificationRequired):
        snapshot(gated)
    with pytest.raises(PlatformVerificationRequired):
        restore(gated, snapshot(verified))
    assert gated.verification_required and not gated.session.cookies

def test_gated_account_does_not_spawn_or_consume_recovery_attempt(monkeypatch):
    from mcp.client import stdio
    from chaoxing_learning_mcp import course_tasks, parallel_runner
    gated = AccountSession('gated','fixture-one','fixture')
    gated.logged_in = gated.verification_required = True
    healthy = AccountSession('healthy','fixture-two','fixture')
    states = {'healthy': {'status':'running'}}
    record = {'account_id':'gated','courses':['fixture']}
    retries = {}
    spawn = Mock(side_effect=AssertionError('verification must be checked before a subprocess'))
    monkeypatch.setattr(stdio, 'stdio_client', spawn)
    monkeypatch.setattr(course_tasks, '_accounts', {'gated':gated,'healthy':healthy})
    monkeypatch.setattr(parallel_runner, '_records', {'gated':record})
    monkeypatch.setattr(parallel_runner, '_states', states)
    monkeypatch.setattr(parallel_runner, '_sessions', {})
    monkeypatch.setattr(parallel_runner, '_retries', retries)
    asyncio.run(parallel_runner._remote(record,'fixture-path',1.25))
    assert states['gated']['error_code'] == 'VERIFICATION_REQUIRED'
    assert states['gated']['user_action_required'] and states['gated']['worker_terminal']
    assert parallel_runner.retry_parallel_account('gated')['error_code'] == 'VERIFICATION_REQUIRED'
    assert states['healthy'] == {'status':'running'} and not retries
    spawn.assert_not_called()

def test_foreign_cookie_or_account_rejected():
    a=AccountSession('a','user','fixture')
    with pytest.raises(ValueError,match='MISMATCH'):restore(a,{'account_id':'b','cookies':[]})
    with pytest.raises(ValueError,match='DOMAIN'):restore(a,{'account_id':'a','cookies':[{'name':'x','value':'y','domain':'evil.example'}]})

@pytest.mark.parametrize('failure,code',[(requests.Timeout(),'LOGIN_NETWORK_ERROR'),
    (requests.HTTPError(),'LOGIN_HTTP_ERROR'),(ValueError(),'LOGIN_RESPONSE_INVALID')])
def test_login_errors_are_not_platform_rejections(failure,code):
    a=AccountSession('a','user','fixture');a.session.get=Mock(side_effect=failure)
    result=a.login()
    assert result['error_code']==code and not a._rejected_credentials

def test_actual_platform_rejection_latches_only_this_credential():
    a=AccountSession('a','user','fixture')
    a.session.get=Mock();a.session.post=Mock(return_value=Mock(json=lambda:{'status':False,'mes':'rejected'}))
    assert a.login()['error_code']=='LOGIN_PLATFORM_REJECTED'
    assert a.login()['error_code']=='UNCHANGED_REJECTED_CREDENTIALS'
    a.session.post.assert_called_once()
