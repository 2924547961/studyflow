from types import SimpleNamespace
import pytest
from chaoxing_learning_mcp import course_direct as d, course_tasks as tasks, parallel_runner as p
from chaoxing_learning_mcp import desktop_gateway as g


def test_read_worker_recovery_updates_only_stateless_child_gateway(monkeypatch):
    from unittest.mock import Mock
    monkeypatch.setattr(tasks,'_accounts',{'fixture':object()})
    monkeypatch.setattr(p,'_sessions',{'fixture':object()})
    call=Mock(return_value={'ok':True});monkeypatch.setattr(p,'parallel_account_tool',call)
    args={'recover_read_worker':True}
    assert g.desktop_account_tool('fixture','recover_current_task',args)['ok']
    assert [c.args[1] for c in call.call_args_list]==['refresh_desktop_implementation','desktop_account_tool']
    assert call.call_args.args[2]['arguments']==args


def test_model_preferences_schema_avoids_reserved_pydantic_field():
    from mcp.server.mcpserver.tools import Tool
    tool=Tool.from_function(d.configure_desktop_preferences)
    assert 'reviewer_config' in tool.parameters['properties']
    assert 'model_config' not in tool.parameters['properties']


def test_desktop_route_never_switches_to_another_account(monkeypatch):
    monkeypatch.setattr(tasks,'_accounts',{'a':SimpleNamespace(),'b':SimpleNamespace()})
    monkeypatch.setattr(p,'_sessions',{});monkeypatch.setattr(p,'_local_account',None)
    monkeypatch.setattr(d,'_state',{'account_id':'a'})
    with pytest.raises(ValueError,match='ACCOUNT_BROWSER_NOT_RUNNING'):
        g.desktop_account_tool('b','read_owned_exam_question')
    with pytest.raises(ValueError,match='ACCOUNT_ID_MISMATCH'):
        g.desktop_account_tool('a','smtp_notification_status',{'account_id':'b'})


def test_gateway_refuses_unknown_and_unscoped_actions():
    for request in ({'tool':'eval'}, {'tool':'desktop_account_tool','arguments':{'tool_name':'eval'}}):
        with pytest.raises(ValueError):g.validate_request(request)

def test_mail_status_routes_exact_account(monkeypatch):
    from unittest.mock import Mock
    monkeypatch.setattr(tasks,'_accounts',{'b':SimpleNamespace()})
    monkeypatch.setattr(p,'_sessions',{'b':object()})
    call=Mock(return_value={'enabled':True});monkeypatch.setattr(p,'parallel_account_tool',call)
    assert g.desktop_account_tool('b','smtp_notification_status')['enabled']
    call.assert_called_once_with('b','smtp_notification_status',{'account_id':'b'})

def test_course_inventory_routes_only_selected_account(monkeypatch):
    from unittest.mock import Mock
    monkeypatch.setattr(tasks,'_accounts',{'b':SimpleNamespace()})
    monkeypatch.setattr(p,'_sessions',{'b':object()})
    call=Mock(return_value={});monkeypatch.setattr(p,'parallel_account_tool',call)
    g.desktop_account_tool('b','list_courses')
    call.assert_called_once_with('b','list_courses',{'account_ids':['b']})
    with pytest.raises(ValueError,match='ACCOUNT_ID_MISMATCH'):g.desktop_account_tool('b','list_courses',{'account_ids':['a','b']})


def test_chapter_evidence_does_not_overwrite_model_credentials(monkeypatch):
    original={'model_config':{'key':'memory-only','model':'selected'}}
    monkeypatch.setattr(g,'_preferences',original)
    g.configure_desktop_preferences({'_review_evidence':{'a':{'chapter_id':'1','text':'Source material'}}},True)
    assert original['model_config']['key']=='memory-only'
    assert original['review_evidence']['a']['chapter_id']=='1'
    with pytest.raises(ValueError):g.configure_desktop_preferences({'_review_evidence':{'a':{'text':'no chapter'}}})


def test_partial_preferences_preserve_auto_review(monkeypatch):
    monkeypatch.setattr(g,'_preferences',{'auto_review':True})
    assert g.configure_desktop_preferences(course_queues={'a':['course']})['auto_review'] is True
    assert g.configure_desktop_preferences(auto_review=False)['auto_review'] is False
    assert g.configure_desktop_preferences()['auto_review'] is False


def test_desktop_route_installs_allowlist_without_manual_refresh(monkeypatch):
    from unittest.mock import Mock
    monkeypatch.setattr(tasks,'_accounts',{'a':SimpleNamespace()})
    monkeypatch.setattr(p,'_sessions',{'a':object()})
    monkeypatch.setattr(p,'REVIEW_TOOLS',set())
    call=Mock(return_value={});monkeypatch.setattr(p,'parallel_account_tool',call)
    g.desktop_account_tool('a','control_owned_video',{'action':'inspect'})
    assert 'control_owned_video' in p.REVIEW_TOOLS
    assert 'eval' not in p.REVIEW_TOOLS
def test_imported_account_without_worker_has_normal_stopped_browser_status(monkeypatch):
    from chaoxing_learning_mcp import desktop_gateway as gateway,course_tasks,course_direct,parallel_runner
    monkeypatch.setattr(course_tasks,'_accounts',{'fixture':object()})
    monkeypatch.setattr(course_direct,'_state',{'account_id':'other'})
    monkeypatch.setattr(parallel_runner,'_sessions',{})
    monkeypatch.setattr(parallel_runner,'_local_account',None)
    result=gateway.desktop_account_tool('fixture','browser_status')
    assert result['running'] is False and result['state']=='not_started'
    assert result['account_id']=='fixture'
    health=gateway.desktop_account_tool('fixture','runtime_health')
    assert health['account_id']=='fixture' and health['state']=='not_started'
    assert health['browser_polled'] is False


def test_pairing_preferences_never_return_saved_model_credentials(monkeypatch):
    monkeypatch.setattr(g,'_preferences',{'model_config':{'model':'chosen','key':'fixture-private'},
        'profiles':{'Chosen':{'key':'fixture-private','endpoint':'https://example.com'}}})
    assert 'fixture-private' not in str(g.public_preferences())
    assert g.public_preferences()['model_config']['model']=='chosen'
    assert g._preferences['model_config']['key']=='fixture-private'


def test_exam_entry_starts_only_selected_workspace_and_idle_status_does_not_start_it(monkeypatch):
    from unittest.mock import Mock
    monkeypatch.setattr(tasks,'_accounts',{'a':object()})
    monkeypatch.setattr(p,'_sessions',{});monkeypatch.setattr(p,'_local_account',None)
    monkeypatch.setattr(p,'_states',{})
    monkeypatch.setattr(d,'_state',{'account_id':'other'})
    start=Mock(return_value={'status':'starting'});monkeypatch.setattr(p,'start_account_workspace',start)
    assert g.desktop_account_tool('a','owned_exam_finish_status')['progress']['state']=='not_started'
    start.assert_not_called()
    result=g.desktop_account_tool('a','open_course_exam',{'course_name':'chosen'})
    assert result['error_code']=='ACCOUNT_STARTING' and not result['course_queue_started']
    assert result['course']=='chosen'
    start.assert_called_once_with('a',browser_mode='minimized')
    p._states['a']={'status':'blocked','phase':'setup','error_code':'LOGIN_REJECTED'}
    assert g.desktop_account_tool('a','open_course_exam',{'course_name':'chosen'})['error_code']=='LOGIN_REJECTED'
    assert start.call_count==1


def test_score_page_routes_to_selected_remote_worker(monkeypatch):
    from unittest.mock import Mock
    monkeypatch.setattr(tasks, '_accounts', {'b': SimpleNamespace()})
    monkeypatch.setattr(p, '_sessions', {'b': object()})
    route = Mock(return_value={'platform_write': False})
    monkeypatch.setattr(p, 'parallel_account_tool', route)
    args = {'course_url': 'https://mooc1.chaoxing.com/example'}
    assert g.desktop_account_tool('b', 'inspect_course_score_page', args) == {'platform_write': False}
    route.assert_called_once_with('b', 'inspect_course_score_page', {**args, 'account_id': 'b'})
    with pytest.raises(ValueError, match='ACCOUNT_ID_MISMATCH'):
        g.desktop_account_tool('b', 'inspect_course_score_page', {**args, 'account_id': 'a'})
