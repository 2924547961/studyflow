from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

from bs4 import BeautifulSoup
import pytest
import requests

from chaoxing_learning_mcp import exam_inventory as exams


HOME = "https://mooc2-ans.chaoxing.com/mooc2-ans/mycourse/stu"
LIST = "https://mooc1.chaoxing.com" + exams.LIST_PATH


def dom(source):
    return BeautifulSoup(source, "html.parser")


def home(link=LIST):
    fields = {"courseid": "1", "clazzid": "2", "cpi": "3", "t": "4", "enc": "example student",
              "examEnc": "example exam", "openc": ""}
    inputs = "".join(f'<input id="{k}" value="{v}">' for k, v in fields.items())
    return dom(inputs + f'<ul class="nav-content"><li dataname="ks"><a data-url="{link}">考试</a></li></ul>')


def test_navigation_selects_only_the_enrolled_course_list():
    result = exams.exam_navigation(home(), HOME)
    assert urlsplit(result).path == exams.LIST_PATH
    assert parse_qs(urlsplit(result).query, keep_blank_values=True) == {
        "courseid": ["1"], "clazzid": ["2"], "cpi": ["3"], "t": ["4"], "ut": ["s"],
        "enc": ["example exam"], "stuenc": ["example student"], "openc": [""],
    }
    for link in (LIST.replace("mooc1.chaoxing.com", "chaoxing.com.example.org"), "/exam/start"):
        assert exams.exam_navigation(home(link), HOME) is None


def test_redirect_and_course_agreement_do_not_look_like_empty_exam_lists():
    account = SimpleNamespace(get=Mock(return_value=SimpleNamespace(url="https://passport2.chaoxing.com/login")))
    result = exams.inspect_exams_from_home(account, HOME, home())
    assert result["status"] == "unknown" and not result["all_pages_verified"]
    assert account.get.call_count == 1
    soup = home()
    soup.append(dom('<input id="notAgreeCommitment" value="true">').input)
    result = exams.inspect_exams_from_home(account, HOME, soup)
    assert result["reason"] == "course_agreement_required" and account.get.call_count == 1


def list_page(body, pager="", selected="全部"):
    options = []
    for name, number in (("全部", "0"), ("已完成", "2"), ("未完成", "1")):
        flag = "checked" if name == selected else ""
        options.append(f'<label><input type="radio" name="group-radio" data="{number}" {flag}>{name}</label>')
    return f'''<div class="main task-list"><div class="has-content">
        <div class="filter"><span class="ipt-radio">{selected}</span>
        <div class="operate-list-group">{"".join(options)}</div></div>{body}
        <div class="pagePosition"><div class="pageDiv" id="page">{pager}</div></div></div></div>
        <div style="display: none">提示 参加考试 未完成</div>'''


def test_reads_only_exam_rows_and_never_follows_entry_controls():
    body = '''<div class="bottomList"><ul>
        <li><div role="button" onclick="openExam()"><div class="right-content">
        <p class="overHidden2 fl">美学导论</p><p class="status fl">已完成</p></div></div>
        <div class="time notOver">完成100%任务点可参加考试</div></li>
        <li><div class="right-content"><p class="overHidden2 fl">史学</p><p class="status fl">待做</p></div></li>
        <li><div class="right-content"><p class="overHidden2 fl">绘画</p><p class="status fl">已结束</p></div></li>
        </ul></div>'''
    response = SimpleNamespace(content=list_page(body).encode(), headers={}, url=LIST)
    account = SimpleNamespace(get=Mock(return_value=response))
    result = exams.inspect_exams_from_home(account, HOME, home())
    assert result["status"] == "observed"
    assert [(item["title"], item["status"]) for item in result["items"]] == [
        ("美学导论", "completed"), ("史学", "pending"), ("绘画", "unknown")]
    assert account.get.call_count == 1
    assert urlsplit(account.get.call_args.args[0]).path == exams.LIST_PATH


def test_filtered_empty_page_and_unrecognized_page_are_not_global_zero():
    empty = '<div class="null-data">暂无考试</div>'
    result = exams.parse_exam_list(dom(list_page(empty, selected="已完成")))
    assert result["explicit_empty"] and not result["all_pages_verified"]
    assert exams.parse_exam_list(dom("<html>暂无考试</html>"))["status"] == "unknown"
    hidden = '<div class="null-data" style="display:none">暂无考试</div>'
    assert exams.parse_exam_list(dom(list_page(hidden)))["status"] == "unknown"


def test_explicit_empty_with_all_filter_and_no_other_page_is_complete():
    empty = '<div class="null-data">暂无考试</div>'
    assert exams.parse_exam_list(dom(list_page(empty)))["all_pages_verified"]
    assert not exams.parse_exam_list(dom(list_page(empty, pager='<a href="?page=2">2</a>')))["all_pages_verified"]


def test_server_cleared_pager_distinguished_from_pending_or_competing_javascript():
    body = '<div class="bottomList"><ul><li><div class="right-content"><p class="overHidden2">试卷</p><p class="status">已过期</p></div></li></ul></div>'
    page = list_page(body)
    clear = '$("#page").html("");'
    confirmed = exams.parse_exam_list(dom(page + f"<script>\n{clear}\nfunction goTask(obj) {{}}\n</script>"))
    assert confirmed["items"][0]["status"] == "unknown" and confirmed["all_pages_verified"]
    for script in ("", f"function clearLater() {{\n{clear}\n}}", clear + "\nactivatePagination('#page');"):
        assert not exams.parse_exam_list(dom(page + f"<script>{script}</script>"))["all_pages_verified"]


def test_rejects_a_list_response_for_a_different_course_class_or_origin():
    account = SimpleNamespace(get=Mock())
    for url in (LIST + "?courseId=11", LIST + "?classId=23", LIST.replace("mooc1", "other")):
        account.get.return_value = SimpleNamespace(url=url)
        result = exams.inspect_exams_from_home(account, HOME, home())
        assert result["status"] == "unknown" and not result["all_pages_verified"]


def test_expired_exam_uses_the_platform_filter_and_the_current_class():
    scope = '?courseid=1&clazzid=2&cpi=3'
    script = ('<script>TestRelationInfo = {"1":{"limitTime":90}};\n'
              '$("#page").html("");\nfunction changeStatus(obj) { var data=$(obj).attr("data"); '
              'location.href = "/exam-ans/mooc2/exam/exam-list'+scope+'&enc=local&status="+data+"&openc=x"; }</script>')
    row = '<div class="bottomList"><ul><li><div class="right-content"><p class="overHidden2">示例</p><p class="status">已过期</p></div></li></ul></div>'
    empty = '<div class="null-data">暂无考试</div>'
    def fetch(url):
        status = parse_qs(urlsplit(url).query).get('status',['0'])[0]
        name = {'0':'全部','1':'未完成','2':'已完成'}[status]
        source = list_page(empty if status=='2' else row, selected=name) + script
        return SimpleNamespace(url=url, content=source.encode(),headers={})
    account=SimpleNamespace(get=Mock(side_effect=fetch))
    result=exams.inspect_exams_from_home(account,HOME,home())
    assert result['all_pages_verified']
    assert result['items']==[{'title':'示例','status':'pending','evidence':'已过期（平台筛选：未完成）'}]
    assert len(account.get.call_args_list)==3
    assert all(urlsplit(c.args[0]).path==exams.LIST_PATH for c in account.get.call_args_list)


def paged_html(entries, current, total, clazz="2"):
    rows = []
    for title, handler in entries:
        rows.append(f'<li><div role="button" onclick="{handler}"><div class="right-content">'
                    f'<p class="overHidden2">{title}</p><p class="status">待做</p></div></div></li>')
    body = '<div class="bottomList"><ul>' + "".join(rows) + "</ul></div>"
    script = f'''<script>TestRelationInfo = {{"123":{{"limitTime":90}}}};
        $("#page").paging({{
            nowPage : {current}, pageNum : {total}, buttonNum : 6, callback : function(num) {{
                location.href = "/exam-ans/mooc2/exam/exam-list?courseid=1&clazzid={clazz}&cpi=3&enc=x&status=0&pageNum=" + num+"&openc=x&topicid=0";
            }}
        }});</script>'''
    return list_page(body) + script


def paged_account(get_html):
    def fetch(url):
        page_number = int(parse_qs(urlsplit(url).query).get("pageNum", ["1"])[0])
        html = get_html(page_number)
        return SimpleNamespace(url=url, content=html.encode(), headers={})
    return SimpleNamespace(get=Mock(side_effect=fetch))


def test_follows_only_observed_pager_and_keeps_distinct_same_named_exams():
    pages = [[("同名", "goTest(1,123456,10)"), ("期中", "goTest(1,123457,0)")], [("同名", "goTest(1,123458,0)")]]
    account = paged_account(lambda n: paged_html(pages[n - 1], n, 2))
    result = exams.inspect_exams_from_home(account, HOME, home())
    assert result["all_pages_verified"] and result["pages_read"] == result["total_pages"] == 2
    assert [r["title"] for r in result["items"]] == ["同名", "期中", "同名"]
    assert all(urlsplit(c.args[0]).path == exams.LIST_PATH for c in account.get.call_args_list)
    assert parse_qs(urlsplit(account.get.call_args_list[1].args[0]).query)["pageNum"] == ["2"]
    assert "goTest" not in str(result)


@pytest.mark.parametrize("failure", ["changed_class", "transport", "wrong_page", "changed_total", "short_page"])
def test_pagination_preserves_verified_rows_when_later_pages_fail(failure):
    def get_html(n):
        row = [(f"{n}甲", ""), (f"{n}乙", "")]
        if n == 1:
            return paged_html(row, 1, 3, clazz="8" if failure == "changed_class" else "2")
        if n == 2:
            if failure == "transport":
                raise requests.Timeout()
            if failure == "wrong_page":
                return paged_html(row, 1, 3)
            if failure == "changed_total":
                return paged_html(row, 2, 4)
            if failure == "short_page":
                return paged_html(row[:1], 2, 3)
        return paged_html(row, n, 3)
    account = paged_account(get_html)
    result = exams.inspect_exams_from_home(account, HOME, home())
    assert not result["all_pages_verified"] and result["reason"]
    assert [r["title"] for r in result["items"][:2]] == ["1甲", "1乙"]
    assert result["pages_read"] == (3 if failure == "short_page" else 1)
    if failure == "changed_class":
        assert account.get.call_count == 1


def test_pager_keeps_ambiguous_titles_and_marks_them():
    account = paged_account(lambda n: paged_html([("同名", "goTest(this, 0)")], n, 2))
    result = exams.inspect_exams_from_home(account, HOME, home())
    assert not result["all_pages_verified"] and len(result["items"]) == 2
    assert all(r["identity_unverified"] for r in result["items"])
