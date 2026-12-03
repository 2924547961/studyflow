from types import SimpleNamespace
from unittest.mock import Mock

from chaoxing_learning_mcp import course_completion_audit as audit
from chaoxing_learning_mcp import course_inventory


def test_reuses_enrollment_within_account_and_checks_only_requested_section(monkeypatch):
    course_url = 'https://mooc1.chaoxing.com/visit/stucoursemiddle?courseid=1'
    response = SimpleNamespace(url=course_url, content=b'<html></html>', headers={})
    account = SimpleNamespace(account_id='test',verification_required=False,get=Mock(return_value=response),
                              list_courses=Mock(return_value={'inventory_confirmed':True,'courses':[{'url':course_url,'name':'Example','course_id':'1'}]}))
    directory=Mock(return_value={'directory_progress':None})
    monkeypatch.setattr(course_inventory,'inspect_directory',directory)
    result=audit.inspect_course_completion(account,course_url,['directory'])
    assert 'directory' in result and 'exams' not in result and 'homework' not in result
    assert audit.enrolled_course(account,course_url)['name']=='Example'
    assert audit.enrolled_course(account,course_url+'9') is None and account.list_courses.call_count==1
    account.verification_required=True
    labels=audit.cached_course_labels(account)
    assert labels['courses']==[{'name':'Example','course_id':'1'}] and not labels['platform_request']
    assert audit.inspect_course_completion(account,course_url)['reason']=='verification_required'
    assert account.get.call_count==1 and directory.call_count==1
