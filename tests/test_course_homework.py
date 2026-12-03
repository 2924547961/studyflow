from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import parse_qs, urlparse

from bs4 import BeautifulSoup
import pytest
import requests

from chaoxing_learning_mcp import course_tasks, desktop_gateway, homework, grade_audit


HOME = 'https://mooc1.chaoxing.com/course/test'
LIST = 'https://mooc1.chaoxing.com/mooc2/work/list'


def home_page():
    fields = dict(courseid='1', clazzid='2', cpi='3', t='4', enc='student-fixture', workEnc='assignment-fixture')
    html = ''.join(f'<input id="{key}" value="{value}">' for key, value in fields.items())
    html += f'<ul class="nav-content"><li dataname="zy"><a data-url="{LIST}">作业</a></li></ul>'
    return BeautifulSoup(html, 'html.parser')


def page(rows='', counts='0/0', selected='0'):
    return (f'<div class="work-progress-box">{counts}</div>'
            f'<input name="group-radio" data="{selected}" checked>' + rows)


def reply(url, html):
    return SimpleNamespace(url=url, content=html.encode(), headers={})


def test_normal_assignment_navigation_requires_native_work_field():
    soup = home_page()
    target = grade_audit.homework_navigation(soup, HOME)
    query = parse_qs(urlparse(target).query)
    assert query['enc'] == ['assignment-fixture'] and query['stuenc'] == ['student-fixture']
    soup.select_one('#workEnc').decompose()
    assert grade_audit.homework_navigation(soup, HOME) is None


@pytest.mark.parametrize('source,state,reason', [
    (page('<div class="null-data">暂无作业</div>'), 'no_assignments', None),
    (page('<div class="null-data">暂无作业</div>', selected='1'), 'partial', 'inventory_coverage_incomplete'),
    (page('', counts='0/2'), 'partial', 'inventory_coverage_incomplete'),
    ('<p>无权限的操作！</p>', 'unavailable', 'access_denied'),
])
def test_empty_and_unsupported_are_distinct(source, state, reason):
    account = SimpleNamespace(account_id='assigned', get=lambda url: reply(url, source))
    result = homework.inspect_homework_from_home(account, HOME, home_page())
    assert result['state'] == state and result.get('reason') == reason
    assert result['all_pages_verified'] == (state == 'no_assignments')


def test_verified_pagination_follows_only_same_course_list():
    target = grade_audit.homework_navigation(home_page(), HOME)
    second = target + '&page=2'
    markup = (
        '<li><a href="/work/view?workId=11">待完成事项的分析</a><span>待批阅</span></li>'
        f'<a rel="next" href="{second}">下一页</a>'
        f'<a rel="next" href="{LIST}?courseId=10&amp;classId=2">其他课</a>')
    rows = '<li><a href="/work/do?workId=12">第二周实验</a><span>未交</span></li>'
    account = SimpleNamespace(account_id='assigned', get=Mock(side_effect=[
        reply(target, page(markup, '1/2')), reply(second, page(rows, '1/2'))]))
    result = homework.inspect_homework_from_home(account, HOME, home_page())
    assert result['all_pages_verified'] and result['pages_checked'] == 2
    assert [row['status'] for row in result['items']] == ['submitted', 'pending']
    assert [call.args[0] for call in account.get.call_args_list] == [target, second]


def test_native_rows_keep_identical_titles_and_never_open_handlers():
    target = grade_audit.homework_navigation(home_page(), HOME)
    rows = ''.join(
        f'<li role="button" onclick="openWork()" aria-label="作业"><div class="right-content">'
        f'<p class="overHidden2 fl">实验报告</p><p class="status fl">{badge}</p></div></li>'
        for badge in ('待批阅', '未交'))
    body = f'<div class="main task-list"><div class="bottomList"><ul>{rows}</ul></div></div>'
    account = SimpleNamespace(account_id='assigned', get=Mock(return_value=reply(target, page(body, '1/2'))))
    result = homework.inspect_homework_from_home(account, HOME, home_page())
    assert result['all_pages_verified'] and result['progress'] == {'completed': 1, 'total': 2}
    assert [(entry['status'], entry['row']) for entry in result['items']] == [('submitted', 1), ('pending', 2)]
    assert all('url' not in entry and entry['work_id'] is None for entry in result['items'])
    account.get.assert_called_once_with(target)


@pytest.mark.parametrize('badge,review_status', [('已互评', 'peer_reviewed'), ('待互评', 'peer_review_pending')])
def test_peer_review_and_submission_of_the_same_work_are_separate_rows(badge, review_status):
    target = grade_audit.homework_navigation(home_page(), HOME)
    rows = ''.join(f'<li data-work-id="17"><span class="tag">互评</span><div class="right-content">'
                   f'<p class="overHidden2">结课作业</p><p class="status">{row_label}</p></div></li>'
                   for row_label in (badge, '已完成'))
    body = f'<div class="main task-list"><div class="bottomList"><ul>{rows}</ul></div></div>'
    account = SimpleNamespace(account_id='assigned', get=Mock(return_value=reply(target, page(body, '1/1'))))
    result = homework.inspect_homework_from_home(account, HOME, home_page())
    assert result['all_pages_verified'] and len(result['items']) == 2
    assert [(row['role'], row['status'], row['status_evidence']) for row in result['items']] == [
        ('peer_review', review_status, badge), ('assignment', 'submitted', '已完成')]


def test_native_data_link_supplies_identity_without_disclosing_link():
    target = grade_audit.homework_navigation(home_page(), HOME)
    assignment = 'https://mooc1.chaoxing.com/mooc-ans/mooc2/work/task?courseId=1&amp;classId=2&amp;workId=35&amp;enc=fixture'
    row = (f'<li role="button" data="{assignment}"><div class="right-content">'
           '<p class="overHidden2 fl">作业提交入口</p><p class="status fl">待批阅</p></div></li>')
    body = f'<div class="main task-list"><div class="bottomList"><ul>{row}</ul></div></div>'
    account = SimpleNamespace(account_id='assigned', get=Mock(return_value=reply(target, page(body, '1/1'))))
    result = homework.inspect_homework_from_home(account, HOME, home_page())
    assert result['state'] == 'inventory_observed' and result['items'][0]['work_id'] == '35'
    assert 'enc=' not in str(result)
    account.get.assert_called_once_with(target)


def test_unknown_native_status_keeps_the_platform_label_without_url():
    target = grade_audit.homework_navigation(home_page(), HOME)
    row = ('<li><div class="right-content"><p class="overHidden2">实验</p>'
           '<p class="status">尚未发布 https://example.org/status</p></div></li>')
    html = f'<div class="main task-list"><div class="bottomList"><ul>{row}</ul></div></div>'
    account = SimpleNamespace(account_id='assigned', get=Mock(return_value=reply(target, page(html, '0/1'))))
    item = homework.inspect_homework_from_home(account, HOME, home_page())['items'][0]
    assert item['status'] == 'unknown' and item['status_evidence'] == '尚未发布'


def test_page_two_disconnect_preserves_verified_rows():
    target = grade_audit.homework_navigation(home_page(), HOME)
    rows = ('<li><a href="/work/do?workId=12">实验</a><span>未交</span></li>'
            f'<a rel="next" href="{target}&page=2">下一页</a>')
    account = SimpleNamespace(account_id='assigned', get=Mock(side_effect=[
        reply(target, page(rows, '0/2')), requests.Timeout()]))
    result = homework.inspect_homework_from_home(account, HOME, home_page())
    assert result['state'] == 'partial' and result['reason'] == 'request_failed'
    assert not result['all_pages_verified'] and len(result['items']) == 1


def native_pages(rows, current, count=2, progress='13/14', override_script=None):
    fields = dict(courseId='1', classId='2', cpi='3', enc='list-fixture', status='0', topicId='0')
    inputs = ''.join(f'<input id="{key}" value="{value}">' for key, value in fields.items())
    cards = ''.join(f'<li><a href="/work/view?workId={number}">实验 {number}</a>'
                    f'<span>{status}</span></li>' for number, status in rows)
    script = override_script or f'''$("#page").paging({{
        nowPage : {current}, pageNum : {count}, buttonNum : 9, callback : function(num) {{
          location.href = "/mooc-ans/mooc2/work/list?courseId=" + courseId + "&classId=" + classId
            + "&cpi=" + cpi + "&enc=" + enc + "&status=" + status + "&pageNum=" + num + "&topicId=" + topicId;
        }}
    }});'''
    return (page(cards, progress) + inputs + '<div class="pagePosition"><div class="pageDiv" id="page"></div></div>'
            + f'<script>{script}</script>')


def test_native_js_pagination_reads_page_two_and_redacts_navigation():
    target = grade_audit.homework_navigation(home_page(), HOME)
    def get(url):
        if url == target:
            return reply(url, native_pages([(n, '已完成') for n in range(1, 13)], 1))
        assert urlparse(url).path == '/mooc-ans/mooc2/work/list'
        assert parse_qs(urlparse(url).query) == {
            'courseId': ['1'], 'classId': ['2'], 'cpi': ['3'], 'enc': ['list-fixture'],
            'status': ['0'], 'pageNum': ['2'], 'topicId': ['0']}
        return reply(url, native_pages([(13, '待批阅'), (14, '未交')], 2))
    account = SimpleNamespace(account_id='assigned', get=Mock(side_effect=get))
    result = homework.inspect_homework_from_home(account, HOME, home_page())
    assert result['all_pages_verified'] and result['pages_checked'] == 2
    assert len(result['items']) == 14 and result['items'][-1]['status'] == 'pending'
    assert account.get.call_count == 2 and 'list-fixture' not in str(result)


def test_page_one_repeated_for_next_request_is_not_verified():
    target = grade_audit.homework_navigation(home_page(), HOME)
    html = native_pages([(1, '未交')], 1, progress='0/1')
    account = SimpleNamespace(account_id='assigned', get=lambda url: reply(url, html))
    result = homework.inspect_homework_from_home(account, HOME, home_page())
    assert not result['all_pages_verified'] and result['reason'] == 'pagination_changed'
    assert len(result['items']) == 1


@pytest.mark.parametrize('duplicate_review', [False, True])
def test_multisite_review_row_does_not_invalidate_assignment_progress(duplicate_review):
    target = grade_audit.homework_navigation(home_page(), HOME)
    review = ('<div class="main task-list"><div class="bottomList"><ul><li><div class="right-content">'
              '<p class="overHidden2">同伴互评活动</p><p class="status">待互评</p></div></li></ul></div></div>')
    def get(url):
        if url == target:
            return reply(url, native_pages([(n, '已完成') for n in range(1, 12)], 1, progress='15/16') + review)
        rows = [(n, '已完成') for n in range(12, 16)] + [(16, '未交')]
        return reply(url, native_pages(rows, 2, progress='15/16') + (review if duplicate_review else ''))
    account = SimpleNamespace(account_id='assigned', get=Mock(side_effect=get))
    result = homework.inspect_homework_from_home(account, HOME, home_page())
    assert result['native_page_sequence_verified'] and result['assignment_progress_reconciled']
    assert result['assignment_identity_coverage'] == 'work_ids'
    assert result['all_pages_verified'] is (not duplicate_review)
    assert result['peer_review_identity_coverage'] == ('ambiguous' if duplicate_review else 'page_rows')
    assert len(result['items']) == (18 if duplicate_review else 17)
    if duplicate_review:
        assert result['reason'] == 'cross_page_identity_unverified'


def test_changed_page_callback_does_not_follow_an_unobserved_route():
    html = native_pages([(1, '已提交')], 1, progress='1/1').replace('location.href = "/mooc-ans/', 'location.href = "/unexpected/')
    account = SimpleNamespace(account_id='assigned', get=Mock(side_effect=lambda url: reply(url, html)))
    result = homework.inspect_homework_from_home(account, HOME, home_page())
    assert result['reason'] == 'pagination_unrecognized' and not result['all_pages_verified']
    assert len(result['items']) == 1 and account.get.call_count == 1


def test_only_selected_enrolment_and_account(monkeypatch):
    account = SimpleNamespace(account_id='assigned', verification_required=False,
        list_courses=lambda: {'inventory_confirmed': True, 'courses': [{'url': HOME}]}, get=Mock())
    monkeypatch.setitem(course_tasks._accounts, 'assigned', account)
    assert homework.inspect_course_homework('assigned', HOME + '-other')['reason'] == 'enrolled_course_unavailable'
    account.get.assert_not_called()
    with pytest.raises(ValueError, match='ACCOUNT_ID_MISMATCH'):
        desktop_gateway.desktop_account_tool('assigned', 'inspect_course_homework', {'account_id': 'other'})
