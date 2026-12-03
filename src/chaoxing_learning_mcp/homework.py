"""Read-only assignment inventory from an enrolled course or its open list page."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse, urljoin, parse_qs, urlencode

import requests
from bs4 import BeautifulSoup

from . import course_extension as bridge
from .client import _response_text, PlatformVerificationRequired
from .workflow_support import parse_due_time

LIST_PATHS = ('/mooc2/work/list', '/mooc-ans/mooc2/work/list')
PENDING = re.compile(r'未提交|待提交|未完成|待完成|未交|待做|待作答|未作答|被退回|已打回')
SUBMITTED = re.compile(r'已提交|已批阅|已批改|已完成|待批阅|待批改|已交')

def _scope(url):
    values = {k.lower(): v[0] for k, v in parse_qs(urlparse(url).query).items()}
    return values.get('courseid', ''), values.get('classid') or values.get('clazzid', '')


@dataclass
class _ListPage:
    items: list
    progress: dict | None
    all_filter: bool
    empty: bool
    links: list
    error: str | None = None
    page_number: int | None = None
    page_count: int | None = None
    pager_issue: str | None = None


_PAGER_START = re.compile(r"""\$\(\s*['"]#page['"]\s*\)\s*\.paging\s*\(""")
_PAGER_HREF = ('"/mooc-ans/mooc2/work/list?courseId="+courseId+"&classId="+classId'
               '+"&cpi="+cpi+"&enc="+enc+"&status="+status+"&pageNum="+num+"&topicId="+topicId')


def _read_native_pager(soup, page_url, page):
    """Read the normal list-page callback as data, without executing page scripts."""
    scripts = [str(tag.string or '') for tag in soup.select('script:not([src])')]
    configs = [source[match.end():] for source in scripts for match in _PAGER_START.finditer(source)]
    if not configs:
        return
    page.pager_issue = 'pagination_unrecognized'
    if len(configs) != 1 or len(soup.select('.pagePosition > .pageDiv#page')) != 1:
        return
    config = re.match(r'\s*\{(.*?)\}\s*\)', configs[0], re.S)
    if not config:
        return
    body = re.sub(r'\s+', '', config[1]).replace("'", '"')
    current = re.search(r'(?:^|,)nowPage:(\d+)(?:,|$)', body)
    total = re.search(r'(?:^|,)pageNum:(\d+)(?:,|$)', body)
    callback = re.search(r'callback:function\(num\)\{.*?(?:window\.)?location\.href=([^;}]+)', body)
    if not (current and total and callback and callback[1] == _PAGER_HREF):
        return
    current, total = int(current[1]), int(total[1])
    if not 1 <= current <= total:
        return
    params = {}
    for key in ('courseId', 'classId', 'cpi', 'enc', 'status', 'topicId'):
        fields = soup.select(f'input[id="{key}"]')
        if len(fields) != 1 or not fields[0].has_attr('value'):
            return
        params[key] = fields[0]['value']
    if ((params['courseId'], params['classId']) != _scope(page_url)
            or not params['cpi'] or not params['enc'] or params['status'] != '0'):
        return
    query = parse_qs(urlparse(page_url).query, keep_blank_values=True)
    if any(key in query and query[key] != [params[key]] for key in ('cpi', 'status', 'topicId')):
        return
    page.page_number = current
    page.page_count = total
    page.pager_issue = None
    page.links = []
    if current < total:
        params['pageNum'] = current + 1
        next_url = urljoin(page_url, '/mooc-ans/mooc2/work/list')
        page.links.append(next_url + '?' + urlencode(params))


def _work_page(page_url, html_source):
    soup = BeautifulSoup(html_source, 'html.parser')
    text = soup.get_text(' ', strip=True)
    count = soup.select_one('.work-progress-box')
    match = re.search(r'(\d+)\s*/\s*(\d+)', count.get_text(' ', strip=True)) if count else None
    progress = None
    if match and int(match[1]) <= int(match[2]):
        progress = {'completed': int(match[1]), 'total': int(match[2])}
    selected = soup.select('input[name="group-radio"][checked]')
    all_filter = len(selected) == 1 and selected[0].get('data') == '0'
    empty = any(node.get_text(strip=True) == '暂无作业' for node in soup.select('.null-data'))
    if re.search(r'无权限的操作|无权访问|没有权限', text):
        return _ListPage([], None, False, False, [], 'access_denied')
    if re.search(r'请先登录|请先完成.{0,8}验证|请完成.{0,8}验证码', text):
        return _ListPage([], None, False, False, [], 'authentication_required')
    links = []
    base = urlparse(page_url)
    for anchor in soup.select('a[rel~=next], .pagination a[href], .paging a[href], .pageDiv a[href], a.next[href]'):
        url = urljoin(page_url, anchor.get('href', ''))
        parsed = urlparse(url)
        if (parsed.scheme == base.scheme and parsed.netloc == base.netloc and parsed.path == base.path
                and all(_scope(page_url)) and _scope(url) == _scope(page_url)
                and not anchor.has_attr('disabled') and anchor.get('aria-disabled') != 'true'
                and url != page_url and url not in links):
            links.append(url)
    page = _ListPage(_parse_rows(page_url, soup), progress, all_filter, empty, links)
    _read_native_pager(soup, page_url, page)
    return page


def parse_homework_inventory(page_url: str, html_source: str) -> dict[str, Any]:
    """Extract explicit assignment links and deadlines; never infer list completeness."""
    from .quiz import validate_study_url
    validate_study_url(page_url)
    if urlparse(page_url).path not in LIST_PATHS:
        raise ValueError('a homework list URL is required')
    items = _parse_rows(page_url, BeautifulSoup(html_source, 'html.parser'))
    return {'items': items, 'coverage': 'observed_page_only', 'all_pages_verified': False,
            'platform_write': False, 'evidence': 'controller-supplied DOM; unsupported structures remain unknown'}


def _parse_rows(page_url, soup):
    from .quiz import validate_study_url
    course_id, class_id = _scope(page_url)
    items, seen, parsed_rows = [], set(), set()

    def add_row(row, title, status_text, href=None, work_id=None, *, native=False):
        if any(parent.has_attr('hidden') or parent.get('aria-hidden') == 'true'
               or re.search(r'display\s*:\s*none', str(parent.get('style', '')))
               for parent in (row, *row.parents)):
            return
        pending = PENDING.search(status_text)
        done = SUBMITTED.search(status_text)
        status = 'pending' if pending and not done else 'submitted' if done and not pending else 'unknown'
        evidence = (pending or done).group() if status != 'unknown' else None
        if native:
            evidence = re.sub(r'(?:https?://|www\.)\S+', '', status_text).strip()[:50] or None
            if evidence == '待互评':
                status = 'peer_review_pending'
            elif evidence == '已互评':
                status = 'peer_reviewed'
        due_match = re.search(r'(?:截止(?:时间)?|结束时间)\s*[:：]?\s*(20\d{2}[年/.-]\d{1,2}[月/.-]\d{1,2}日?\s+\d{1,2}:\d{2}(?::\d{2})?)', row.get_text(' ', strip=True))
        due = parse_due_time(due_match[1]) if due_match else None
        link_course, link_class = _scope(href or '')
        role = 'peer_review' if status in ('peer_reviewed', 'peer_review_pending') else 'assignment'
        key = (link_course or course_id, link_class or class_id, work_id, role)
        if work_id and key in seen:
            return
        if work_id:
            seen.add(key)
        items.append({'course_id': key[0], 'class_id': key[1], 'work_id': work_id,
                      'title': title, 'url': None if native else href, 'status': status, 'role': role,
                      'status_evidence': evidence,
                      'due_at': due.isoformat() if due else None,
                      'deadline_evidence': due_match[0] if due_match else None})
        parsed_rows.add(id(row))

    # The normal task-list page renders a row with a native click handler and
    # separate title/status paragraphs. Reading it never opens the assignment.
    for row in soup.select('.main.task-list .bottomList > ul > li'):
        title = row.select_one('.right-content > p.overHidden2')
        status = row.select_one('.right-content > p.status')
        if title and title.get_text(strip=True):
            href = urljoin(page_url, row.get('data', ''))
            parsed = urlparse(href)
            native_link = (parsed.scheme == 'https' and parsed.netloc == urlparse(page_url).netloc
                           and parsed.path in ('/mooc2/work/task', '/mooc-ans/mooc2/work/task'))
            work_id = parse_qs(parsed.query).get('workId', [None])[0] if native_link else None
            add_row(row, title.get_text(' ', strip=True), status.get_text(' ', strip=True) if status else '',
                    href if native_link else None, work_id or row.get('data-work-id') or row.get('data-workid'),
                    native=True)

    for link in soup.select('a[href]'):
        if link.has_attr('hidden') or link.get('aria-hidden') == 'true' or any(id(p) in parsed_rows for p in link.parents):
            continue
        href = urljoin(page_url, str(link['href']))
        parsed = urlparse(href)
        ids = {k.lower(): v[0] for k, v in parse_qs(parsed.query).items()}
        work_id = ids.get('workid') or ids.get('workanswerid')
        if not work_id or 'work' not in parsed.path.lower():
            continue
        try:
            validate_study_url(href)
        except ValueError:
            continue
        row = link.find_parent(['li', 'tr']) or link.find_parent(class_=re.compile(r'(^|\s)(work-item|work-item-box|work-list-item)(\s|$)'))
        if row is None:
            row = link
        title = link.get('title') or link.get_text(' ', strip=True)
        label = row.select_one('.work-status, .status, .workStatus')
        status_text = label.get_text(' ', strip=True) if label else ' '.join(
            s.strip() for s in row.stripped_strings if s.strip() != title)
        add_row(row, title, status_text, href, work_id)
    return items


def inspect_course_homework(account_id: str, course_url: str) -> dict[str, Any]:
    """Read the selected enrolled course's assignment list, without opening assignments."""
    from . import course_tasks
    from .course_completion_audit import enrolled_course
    from .quiz import validate_study_url

    account = course_tasks._accounts.get(account_id)
    if account is None:
        raise ValueError('UNKNOWN_ACCOUNT')
    validate_study_url(course_url)
    result = _initial_result(account_id)
    try:
        if not enrolled_course(account, course_url):
            return {**result, 'reason': 'enrolled_course_unavailable'}
        home = account.get(course_url)
        return inspect_homework_from_home(account, home.url, BeautifulSoup(_response_text(home), 'html.parser'))
    except PlatformVerificationRequired:
        return {**result, 'reason': 'verification_required'}
    except requests.RequestException:
        return {**result, 'reason': 'request_failed'}


def _initial_result(account_id):
    return {'account_id': account_id, 'state': 'unavailable', 'items': [], 'progress': None,
            'all_pages_verified': False, 'pages_checked': 0, 'platform_write': False}


def _check_inventory_coverage(result, native_pages, empty):
    """Reconcile assigned work separately from peer-review rows on the verified pages."""
    progress = result['progress']
    items = result['items']
    pages = result['pages_checked']
    native_complete = native_pages is not None and pages == native_pages
    result['native_page_sequence_verified'] = native_complete
    if not items:
        if empty and progress == {'completed': 0, 'total': 0}:
            result.update(state='no_assignments', all_pages_verified=True, assignment_progress_reconciled=True)
        return
    assignments = [item for item in items if item['role'] == 'assignment']
    submitted = sum(item['status'] == 'submitted' for item in assignments)
    unknown = sum(item['status'] == 'unknown' for item in assignments)
    totals_match = (progress is not None and progress['total'] == len(assignments)
                    and submitted <= progress['completed'] <= submitted + unknown)
    result['assignment_progress_reconciled'] = totals_match and unknown == 0
    if not totals_match:
        return
    reviews = [item for item in items if item['role'] == 'peer_review']
    for role, rows in (('assignment', assignments), ('peer_review', reviews)):
        anonymous = [row for row in rows if not row['work_id']]
        coverage = 'work_ids'
        if anonymous:
            coverage = 'page_rows'
            # A page/row position is reproducible only inside the observed listing.
            # Matching titles across pages with a missing ID may describe the same work.
            anonymous_titles = {row['title'] for row in anonymous}
            page_by_title = {}
            for row in rows:
                if row['title'] not in anonymous_titles:
                    continue
                if page_by_title.setdefault(row['title'], row['page']) != row['page']:
                    coverage = 'ambiguous'
            if pages > 1 and (role == 'assignment' or not native_complete):
                coverage = 'ambiguous'
        result[role + '_identity_coverage'] = coverage
    if 'ambiguous' in (result['assignment_identity_coverage'], result['peer_review_identity_coverage']):
        result['reason'] = 'cross_page_identity_unverified'
        return
    result.update(state='inventory_observed', all_pages_verified=True)


def inspect_homework_from_home(account, home_url, soup):
    """Inspect the assignment inventory from an already verified enrolled course homepage."""
    from .grade_audit import homework_navigation
    result = _initial_result(account.account_id)
    try:
        if (soup.select_one('input#notAgreeCommitment[value="true"]')
                or soup.select_one('input#notAgreeCourseCommitment[value="0"]')):
            return {**result, 'reason': 'agreement_required'}
        target = homework_navigation(soup, home_url)
        if not target:
            return {**result, 'reason': 'homework_navigation_unavailable'}
        queue = [target]
        visited, seen_items = set(), {}
        all_filters = True
        consistent = True
        native_pages = None
        while queue and len(visited) < 30:
            url = queue.pop(0)
            if url in visited:
                continue
            visited.add(url)
            response = account.get(url)
            if (urlparse(response.url).path not in LIST_PATHS
                    or urlparse(response.url).netloc != urlparse(target).netloc
                    or _scope(response.url) != _scope(target)):
                return {**result, 'reason': 'unexpected_homework_page'}
            page = _work_page(response.url, _response_text(response))
            result['pages_checked'] += 1
            if page.error:
                return {**result, 'reason': page.error}
            if result['pages_checked'] == 1:
                native_pages = page.page_count
            if native_pages is not None and (page.page_number != result['pages_checked'] or page.page_count != native_pages):
                return {**result, 'reason': 'pagination_changed'}
            progress = page.progress
            if result['pages_checked'] == 1:
                result['progress'] = progress
            consistent &= progress == result['progress']
            all_filters &= page.all_filter
            for row_number, item in enumerate(page.items, start=1):
                item.pop('url', None)
                item.update(page=result['pages_checked'], row=row_number)
                key = (item['course_id'], item['class_id'], item['work_id'], item['role'])
                if key[:2] != _scope(target):
                    consistent = False
                    continue
                if item['work_id'] is None:
                    key = ('page_row', result['pages_checked'], row_number)
                if key in seen_items:
                    consistent &= seen_items[key]['status'] == item['status']
                else:
                    seen_items[key] = item
                    result['items'].append(item)
            result['state'] = 'partial'
            if page.pager_issue:
                return {**result, 'reason': page.pager_issue}
            queue.extend(link for link in page.links if link not in visited and link not in queue)
            if all_filters and consistent and progress and not queue:
                _check_inventory_coverage(result, native_pages, page.empty)
        if not result['all_pages_verified']:
            result.setdefault('reason', 'inventory_coverage_incomplete')
        return result
    except PlatformVerificationRequired:
        return {**result, 'reason': 'verification_required'}
    except requests.RequestException:
        return {**result, 'reason': 'request_failed'}


def inspect_homework_browser(browser_id: str, tab_id: str, page_url: str,
                             html_source: str) -> dict[str, Any]:
    """Inspect a fresh homework-list DOM; never reuse chapter/exam submit tools.

    Only the observed empty-list structure is verified. Nonempty assignments
    require their own observed question/save/grading adapter before any writes.
    """
    if not bridge._binding:
        raise ValueError('attach the existing course tab first')
    soup = bridge._check(tab_id, browser_id, page_url, html_source)
    if urlparse(page_url).path not in ('/mooc2/work/list', '/mooc-ans/mooc2/work/list'):
        raise ValueError('a homework list URL is required')
    count = soup.select_one('.work-progress-box')
    match = re.search(r'(\d+)\s*/\s*(\d+)', count.get_text(' ', strip=True)) if count else None
    empty_node = soup.select_one('.null-data')
    empty = bool(empty_node and empty_node.get_text(strip=True) == '暂无作业')
    consistent_empty = bool(empty and match and int(match[1]) == 0 and int(match[2]) == 0)
    selected = soup.select_one('input[name="group-radio"][checked]')
    all_filter = bool(selected and selected.get('data') == '0')
    inventory = parse_homework_inventory(page_url, html_source)
    return {**inventory, 'state': 'no_assignments' if consistent_empty and all_filter else 'inventory_observed' if inventory['items'] else 'needs_homework_adapter',
            'progress': {'completed': int(match[1]), 'total': int(match[2])} if match else None,
            'all_filter_verified': all_filter,
            'platform_write': False, 'automatic_submission_supported': False,
            'next_action': 'continue_course_queue' if consistent_empty and all_filter else 'inspect_visible_homework_items_without_submission',
            'evidence': 'controller-supplied homework DOM; filtered empty lists do not establish absence of assignments'}


TOOLS = (inspect_homework_browser, inspect_course_homework)
