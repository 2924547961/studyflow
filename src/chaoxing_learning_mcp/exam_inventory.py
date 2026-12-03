"""Read the student exam list through navigation exposed on an enrolled course homepage."""
from __future__ import annotations

import json
import re
from collections import Counter
from urllib.parse import parse_qs, parse_qsl, urlencode, urljoin, urlsplit

from bs4 import BeautifulSoup
import requests

from .client import PlatformVerificationRequired, _response_text


LIST_PATH = "/exam-ans/mooc2/exam/exam-list"


def _is_list_url(url):
    target = urlsplit(url)
    return (target.scheme == "https" and (target.hostname or "").endswith(".chaoxing.com")
            and not target.username and not target.password and target.path == LIST_PATH)


def exam_navigation(soup, home_url):
    """Resolve the course menu's exam-list link using that homepage's own fields."""
    links = soup.select('.nav-content li[dataname="ks"] a[data-url]')
    if len(links) != 1:
        return None
    target = urljoin(home_url, links[0]["data-url"])
    if not _is_list_url(target):
        return None
    fields = {node["id"]: node.get("value", "") for node in soup.select("input[id]")}
    if not all(fields.get(k) for k in ("courseid", "clazzid", "cpi", "t", "enc", "examEnc")):
        return None
    if "openc" not in fields:
        return None
    params = dict(parse_qsl(urlsplit(target).query, keep_blank_values=True))
    params.update({k: fields[k] for k in ("courseid", "clazzid", "cpi", "t", "openc")})
    params.update(ut="s", stuenc=fields["enc"], enc=fields["examEnc"])
    return urlsplit(target)._replace(query=urlencode(params), fragment="").geturl()


def _unknown(reason):
    return {"status": "unknown", "items": [], "all_pages_verified": False,
            "reason": reason, "platform_write": False}


def _visible(node):
    for tag in (node, *node.parents):
        if tag.has_attr("hidden") or tag.get("aria-hidden") == "true":
            return False
        if re.search(r"(?:display\s*:\s*none|visibility\s*:\s*hidden)", tag.get("style", ""), re.I):
            return False
    return True


def _exam_item(row):
    title = row.select_one(".right-content p.overHidden2")
    state = row.select_one(".right-content p.status")
    title = title.get_text(" ", strip=True) if title and _visible(title) else ""
    evidence = state.get_text(" ", strip=True) if state and _visible(state) else ""
    categories = {
        "已完成": "completed", "已交卷": "completed", "已提交": "completed", "待批阅": "completed",
        "已互评": "completed",
        "未完成": "pending", "未交卷": "pending", "未提交": "pending", "待完成": "pending", "待做": "pending",
        "未开始": "pending", "待考试": "pending", "未考试": "pending", "待考": "pending", "缺考": "pending",
        "未开考": "upcoming", "尚未开放": "upcoming",
    }
    return {"title": title, "status": categories.get(evidence, "unknown") if title else "unknown",
            "evidence": evidence}


def _all_selected(section):
    selected = section.select(':scope > .filter input[type="radio"][name="group-radio"][checked]')
    return len(selected) == 1 and selected[0].get("data") == "0"


def _has_other_page(soup):
    for tag in soup.select(".pagePosition a, .pagePosition button, .pagePosition [role=button], .pagePosition [onclick]"):
        if (not _visible(tag) or tag.has_attr("disabled") or tag.get("aria-disabled") == "true"
                or tag.get("aria-current") == "page" or "disabled" in tag.get("class", [])):
            continue
        if tag.get_text(strip=True) != "1":
            return True
    return False


_CLEAR_PAGER = re.compile(r"""^\s*\$\(\s*(['"])#page\1\s*\)\.html\(\s*(['"])\2\s*\)\s*;[ \t]*$""", re.M)
_PAGER_REFERENCE = re.compile(r"#page\b|\b(?:pageDiv|pagePosition|pagination|paginate|paging|laypage|pager"
                              r"|totalPages?|pageCount|pageSize|pageNum|pageIndex|hasNextPage)\b", re.I)


def _valid_pager_prefix(prefix):
    if not prefix.strip():
        return True
    metadata = re.fullmatch(r"(?:var\s+)?TestRelationInfo\s*=\s*(\{.*\})\s*;", prefix.strip(), re.S)
    if not metadata:
        return False
    try:
        json.loads(metadata[1])
    except ValueError:
        return False
    return True


def _pager_state(soup):
    empty_commands = 0
    for script in soup.select("script:not([src])"):
        source = str(script.string or "")
        command = _CLEAR_PAGER.search(source)
        if command:
            # The supported template clears its pager at top level before defining event handlers.
            # A conditional, quoted example, or a function body does not prove a one-page result.
            if not _valid_pager_prefix(source[:command.start()]):
                return "other_paging"
            empty_commands += 1
            source = source[command.end():]
        if _PAGER_REFERENCE.search(source):
            return "other_paging"
    if empty_commands:
        controls = soup.select(".pagePosition > .pageDiv#page")
        if empty_commands == 1 and len(controls) == 1 and not controls[0].find() and not controls[0].get_text(strip=True):
            return "single_page"
        return "other_paging"
    return "unconfirmed"


_PAGE_CALLBACK = re.compile(
    r"""^\s*\$\(\s*["']\#page["']\s*\)\s*\.paging\s*\(\s*\{\s*"""
    r"""nowPage\s*:\s*(\d+)\s*,\s*pageNum\s*:\s*(\d+)\s*,\s*buttonNum\s*:\s*\d+\s*,\s*"""
    r"""callback\s*:\s*function\s*\(\s*num\s*\)\s*\{\s*location\.href\s*=\s*"""
    r"""["'](/exam-ans/mooc2/exam/exam-list\?[^"'#\s]*&pageNum=)["']\s*\+\s*num\s*\+\s*"""
    r"""["'](&[^"'#\s]+)["']\s*;?\s*\}\s*\}\s*\)\s*;?""", re.M)


def _page_callback(soup):
    if len(soup.select(".pagePosition > .pageDiv#page")) != 1:
        return None
    callback = None
    for script in soup.select("script:not([src])"):
        source = str(script.string or "")
        match = _PAGE_CALLBACK.search(source)
        if match:
            if callback is not None or not _valid_pager_prefix(source[:match.start()]):
                return None
            current, total = int(match[1]), int(match[2])
            if not 1 <= current <= total:
                return None
            callback = (current, total, match[3], match[4])
            source = source[match.end():]
        if _PAGER_REFERENCE.search(source):
            return None
    return callback


def _page_in_scope(url, origin, scope, number):
    parsed = urlsplit(url)
    if not _is_list_url(url) or parsed.netloc.lower() != origin or parsed.fragment:
        return False
    query = parse_qs(parsed.query, keep_blank_values=True)
    expected = {**scope, "status": "0", "pageNum": str(number)}
    return all(query.get(key) == [value] for key, value in expected.items())


_CARD_IDENTITY = re.compile(r"""^goTest\(\s*['"]?(\d+)['"]?\s*,\s*['"]?(\d+)['"]?\s*,\s*['"]?(\d+)['"]?\s*[,)]""")


def _merge_page(rows, items, combined, seen, course_id):
    """Compare card-local identities in memory. Ambiguous titles remain separate observations."""
    issue = None
    for row, item in zip(rows, items, strict=True):
        entry = row.select_one("div[role][onclick]")
        handler = entry.get("onclick", "").strip() if entry else ""
        # goTest(courseId, tId, id, ...) exposes the scope and test IDs before its volatile arguments.
        identity = _CARD_IDENTITY.match(handler)
        key = identity.groups() if identity and identity[1] == course_id and int(identity[2]) > 0 else None
        title = item["title"]
        if not title or not item["evidence"]:
            issue = "exam_pagination_item_incomplete"
        previous = seen.setdefault(title, [])
        if key and any(other_key == key for other_key, _ in previous):
            issue = "exam_pagination_repeated_row"
            continue
        if previous and (not key or any(not other_key for other_key, _ in previous)):
            item["identity_unverified"] = True
            for other_key, other_item in previous:
                if not key or not other_key:
                    other_item["identity_unverified"] = True
            issue = "exam_pagination_ambiguous_titles"
        previous.append((key, item))
        combined.append(item)
    return issue


def _visible_exam_rows(soup):
    return [node for node in soup.select(".main.task-list > .has-content > .bottomList > ul > li") if _visible(node)]


def _collect_pages(account, url, page, result, expected):
    paging = _page_callback(page)
    if not paging or result["status"] != "observed" or not result.get("all_filter_verified"):
        return
    current, total, _, _ = paging
    result.update(all_pages_verified=False, pages_read=1, total_pages=total)
    if current != 1 or not result["items"]:
        result["reason"] = "exam_pagination_first_page_unverified"
        return
    scope = {key: expected[key] for key in ("courseid", "clazzid", "cpi")}
    origin = urlsplit(url).netloc.lower()
    first_items = result["items"]
    page_size = len(first_items)
    combined, seen = [], {}
    issue = _merge_page(_visible_exam_rows(page), first_items, combined, seen, scope["courseid"])
    result["items"] = combined
    for number in range(2, total + 1):
        _, _, prefix, suffix = paging
        target = urljoin(url, prefix + str(number) + suffix)
        if not _page_in_scope(target, origin, scope, number):
            result["reason"] = "exam_pagination_scope_mismatch"
            return
        try:
            response = account.get(target)
        except PlatformVerificationRequired:
            result.update(reason="exam_pagination_verification_required", user_action_required=True)
            return
        except (requests.RequestException, RuntimeError):
            result["reason"] = "exam_pagination_fetch_interrupted"
            return
        if not _page_in_scope(response.url, origin, scope, number):
            result["reason"] = "exam_pagination_response_mismatch"
            return
        next_page = BeautifulSoup(_response_text(response), "html.parser")
        next_result = parse_exam_list(next_page)
        paging = _page_callback(next_page)
        if (not paging or paging[:2] != (number, total) or next_result["status"] != "observed"
                or not next_result.get("all_filter_verified")):
            result["reason"] = "exam_pagination_page_unverified"
            return
        current_items = next_result["items"]
        if not 1 <= len(current_items) <= page_size or number < total and len(current_items) != page_size:
            issue = "exam_pagination_unexpected_row_count"
        row_issue = _merge_page(_visible_exam_rows(next_page), current_items, combined, seen, scope["courseid"])
        issue = row_issue or issue
        result["pages_read"] = number
    result.update(all_pages_verified=issue is None, reason=issue)


def parse_exam_list(soup):
    sections = soup.select(".main.task-list > .has-content")
    if len(sections) != 1 or not _visible(sections[0]):
        return _unknown("exam_list_markup_unrecognized")
    section = sections[0]
    rows = _visible_exam_rows(soup)
    items = [_exam_item(node) for node in rows]
    empty = any(_visible(tag) and tag.get_text(strip=True) == "暂无考试"
                for tag in section.select(":scope > .null-data"))
    if empty == bool(rows):
        return _unknown("conflicting_or_missing_exam_list")
    all_filter = _all_selected(section)
    # The empty-list declaration covers the selected filter. Nonempty lists need the
    # observed server-rendered instruction that explicitly clears the pager.
    pager = _pager_state(soup)
    verified = (all_filter and not _has_other_page(soup)
                and (pager == "single_page" or empty and pager == "unconfirmed"))
    return {"status": "observed", "items": items, "all_pages_verified": verified,
            "all_filter_verified": all_filter, "explicit_empty": empty,
            "reason": None if verified else "exam_list_coverage_unverified", "platform_write": False}


def _filter_urls(page, current_url):
    """Use only this list's own 'changeStatus' navigation and labelled radio values."""
    selector = '.main.task-list .filter input[name="group-radio"]'
    options = {}
    for radio in page.select(selector):
        label = radio.find_parent('label')
        if not label:
            label = radio.parent.find_next_sibling(class_='operate-list-group')
        name = label.get_text(strip=True) if label else ''
        value = radio.get('data', '')
        if name in ('未完成', '已完成') and value.isdigit():
            options[name] = value
    if len(options) != 2 or len(set(options.values())) != 2:
        return {}
    pattern = (r'function\s+changeStatus\s*\(obj\)\s*\{[^{}]*?location\.href\s*=\s*'
               r'["\x27](/exam-ans/mooc2/exam/exam-list\?[^"\x27\s]+&status=)["\x27]\s*\+\s*data\s*\+\s*'
               r'["\x27](&openc=[^"\x27\s]*)["\x27]')
    for script in page.select('script:not([src])'):
        match = re.search(pattern, script.get_text())
        if match:
            return {name:(value,urljoin(current_url, match[1]+value+match[2])) for name,value in options.items()}
    return {}


def _check_expired(account, page, url, result):
    from . import client
    import requests
    if not result['all_pages_verified']:
        return
    titles = Counter(item['title'] for item in result['items'])
    expired = {r['title']: r for r in result['items'] if r['status'] == 'unknown'
               and r['evidence'] in ('已过期', '已结束') and titles[r['title']] == 1}
    if not expired:
        return
    observed = {title: [] for title in expired}
    original = dict(parse_qsl(urlsplit(url).query))
    for name, (value, target) in _filter_urls(page, url).items():
        scope = dict(parse_qsl(urlsplit(target).query))
        if not all(original.get(k) and original[k] == scope.get(k) for k in ('courseid','clazzid','cpi')):
            return
        try:
            response = account.get(target)
        except (client.PlatformVerificationRequired, requests.RequestException):
            return
        if not _is_list_url(response.url) or urlsplit(response.url).netloc != urlsplit(url).netloc:
            return
        actual = dict(parse_qsl(urlsplit(response.url).query))
        if any(actual.get(k) != scope[k] for k in ('courseid','clazzid','cpi','status')):
            return
        filtered = BeautifulSoup(_response_text(response), 'html.parser')
        checked = filtered.select('.main.task-list .filter input[name="group-radio"][checked]')
        if len(checked) != 1 or checked[0].get('data') != value:
            return
        listing = parse_exam_list(filtered)
        if listing['status'] != 'observed':
            return
        for entry in listing['items']:
            title = entry['title']
            if title in expired and entry['evidence'] == expired[title]['evidence']:
                observed[title].append(name)
    for title, matches in observed.items():
        if len(matches) == 1:
            expired[title]['status'] = 'pending' if matches[0] == '未完成' else 'completed'
            expired[title]['evidence'] += '（平台筛选：'+matches[0]+'）'


def inspect_exams_from_home(account, home_url, soup):
    """Collect the single, observed list without following an exam entry or launch action."""
    fields = {node["id"]: node.get("value", "") for node in soup.select("input[id]")}
    if fields.get("notAgreeCommitment") == "true" or fields.get("notAgreeCourseCommitment") == "0":
        return _unknown("course_agreement_required")
    target = exam_navigation(soup, home_url)
    if not target:
        return _unknown("exam_navigation_unavailable")
    response = account.get(target)
    if not _is_list_url(response.url):
        return _unknown("exam_list_not_returned")
    requested, received = urlsplit(target), urlsplit(response.url)
    if received.netloc.lower() != requested.netloc.lower():
        return _unknown("exam_list_origin_changed")
    expected = dict(parse_qsl(requested.query))
    for key, value in parse_qsl(received.query, keep_blank_values=True):
        field = {"courseid": "courseid", "clazzid": "clazzid", "classid": "clazzid"}.get(key.lower())
        if field and value != expected[field]:
            return _unknown("exam_list_course_mismatch")
    page = BeautifulSoup(_response_text(response), "html.parser")
    result = parse_exam_list(page)
    _collect_pages(account, response.url, page, result, expected)
    _check_expired(account, page, response.url, result)
    return result
