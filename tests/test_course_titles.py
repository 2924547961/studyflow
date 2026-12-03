from chaoxing_learning_mcp.client import parse_courses


def test_finished_label_yields_to_title_only_inside_same_enrollment():
    first = '/visit/stucoursemiddle?courseid=17&amp;clazzid=20'
    other = '/visit/stucoursemiddle?courseid=17&amp;clazzid=21'
    source = (f'<a href="{first}">课程已结束</a>'
              f'<a href="{other}" title="物理实验（乙班）">课程已结束</a>'
              f'<a href="{first}"><span>物理实验（甲班）</span></a>'
              f'<a href="{other}">课程已结束</a>')
    result = parse_courses(source, 'https://mooc1.chaoxing.com')
    assert [(c['course_id'], c['name']) for c in result] == [
        ('courseid:17:clazzid:20', '物理实验（甲班）'), ('courseid:17:clazzid:21', '物理实验（乙班）')]


def test_a_status_label_without_title_evidence_remains_a_status_label():
    source = '<a href="/course?courseId=8&amp;classId=9">课程已结束</a>'
    assert parse_courses(source, 'https://mooc1.chaoxing.com')[0]['name'] == '课程已结束'
