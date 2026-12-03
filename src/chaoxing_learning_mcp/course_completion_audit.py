"""Read the assignment list, exam list and chapter directory from one enrolled course."""
from time import monotonic
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

from . import client, course_inventory


def cached_course_labels(account):
    """Labels only, for matching previously collected results without refreshing the platform."""
    cache = getattr(account, '_completion_enrollment', None)
    return {'account_id': account.account_id, 'snapshot_available': cache is not None,
            'courses': [{'course_id': row['course_id'], 'name': row['name']} for row in cache[1].values()]
                       if cache else [], 'source': 'last_observed_enrollment', 'platform_request': False}


def enrolled_course(account, course_url):
    """Reuse this session's recently observed enrollment while scanning multiple courses."""
    if account.verification_required:
        raise client.PlatformVerificationRequired("platform verification remains pending")
    cached = getattr(account, '_completion_enrollment', None)
    if not cached or monotonic() >= cached[0]:
        listing = account.list_courses()
        if not listing.get('inventory_confirmed'):
            if account.verification_required:
                raise client.PlatformVerificationRequired("platform verification remains pending")
            return None
        courses = {c['url']: c for c in listing['courses']}
        cached = (monotonic() + 600, courses)
        account._completion_enrollment = cached
    return cached[1].get(course_url)


def inspect_course_completion(account, course_url, sections=None):
    from .exam_inventory import inspect_exams_from_home
    from .homework import inspect_homework_from_home

    result = {'account_id': account.account_id, 'platform_write': False}
    supported = ('directory', 'homework', 'exams')
    if sections is not None and (not isinstance(sections, list) or not sections
                                 or any(x not in supported for x in sections)):
        raise ValueError("Select directory, homework or exams")
    stages = [s for s in supported if sections is None or s in sections]
    try:
        course = enrolled_course(account, course_url)
        if course is None:
            return {**result, 'reason': 'enrolled_course_unavailable'}
        home = account.get(course_url)
        source = client._response_text(home)
        soup = BeautifulSoup(source, 'html.parser')
        result['name'] = course['name']
        if result['name'] == '课程已结束':
            heading = soup.select_one('dd.textHidden.colorDeep[title], .course-name, .courseName, .course-title')
            if not heading and soup.select_one('input#courseid[value]') and soup.select_one('input#clazzid[value]'):
                heading = soup.title
            title = heading.get_text(' ', strip=True) if heading else ''
            if title and title not in ('提示', '错误', '课程已结束', '课程', '学习通', '超星泛雅', '登录'):
                result['name'] = title[:180]
        if (soup.select_one('input#notAgreeCommitment[value="true"]') or
                soup.select_one('input#notAgreeCourseCommitment[value="0"]')):
            return {**result, 'reason': 'agreement_required'}
        if urlparse(home.url).scheme != 'https' or not (urlparse(home.url).hostname or '').endswith('.chaoxing.com'):
            return {**result, 'reason': 'unexpected_course_page'}
        for stage in stages:
            try:
                if stage == 'directory':
                    result[stage] = course_inventory.inspect_directory(account, home, source)
                elif stage == 'homework':
                    result[stage] = inspect_homework_from_home(account, home.url, soup)
                else:
                    result[stage] = inspect_exams_from_home(account, home.url, soup)
            except requests.RequestException:
                result[stage] = {'reason': 'request_failed'}
            if account.verification_required:
                return {**result, 'reason': 'verification_required'}
    except client.PlatformVerificationRequired:
        result['reason'] = 'verification_required'
    except requests.RequestException:
        result['reason'] = 'request_failed'
    return result
