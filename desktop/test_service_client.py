from unittest.mock import Mock
import pytest
from core import ActionError
from service_client import ApplicationClient

def test_start_transport_timeout_reuses_request_id_without_replaying_browser_operation():
    adapter=Mock();client=ApplicationClient(adapter)
    adapter.call.side_effect=[ActionError('CONNECTION_OR_RESULT_UNKNOWN'),
        {'id':'original','state':'completed','result':{'confirmed':True}}]
    assert client.run('fixture','review')['confirmed']
    first,second=adapter.call.call_args_list
    assert first==second
    assert first.args[0]=='desktop_application'

def test_closing_frontend_detaches_from_running_job_without_stop_request():
    adapter=Mock();client=ApplicationClient(adapter);client.closed.set()
    result=client.follow({'id':'running','state':'running'})
    assert result['backend_continues']
    adapter.call.assert_not_called()


def test_follow_reattaches_to_original_job_after_a_status_read_failure():
    adapter=Mock();client=ApplicationClient(adapter);client.closed.wait=Mock(return_value=False)
    adapter.call.side_effect=[{'id':'original','state':'running'},
        ActionError('STATUS_CONNECTION_RETRY_PENDING'),
        {'id':'original','state':'completed','result':{'confirmed':True}}]
    assert client.run('fixture','review')['confirmed']
    calls=[item.args[1] for item in adapter.call.call_args_list]
    assert [item['action'] for item in calls]==['start','job','job']
    assert calls[1]['arguments']==calls[2]['arguments']=={'job_id':'original'}


def test_status_read_failures_are_bounded_without_restarting_an_accepted_job():
    adapter=Mock();client=ApplicationClient(adapter);client.closed.wait=Mock(return_value=False)
    adapter.call.side_effect=ActionError('CONNECTION_OR_RESULT_UNKNOWN')
    with pytest.raises(ActionError,match='CONNECTION_OR_RESULT_UNKNOWN'):
        client.follow({'id':'accepted','state':'running'})
    calls=[item.args[1] for item in adapter.call.call_args_list]
    assert len(calls)==4 and all(c=={'action':'job','arguments':{'job_id':'accepted'}} for c in calls)
