from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from playwright.sync_api import Error, TimeoutError

from chaoxing_learning_mcp import course_direct as direct
from chaoxing_learning_mcp.exam import EXAM_PATH
from chaoxing_learning_mcp.exam_browser import PREVIEW_PATH, ExamRun, attempt_key


HOME = 'https://fixture.chaoxing.com'
COURSE = 'Fixture exam'
LIST = HOME + '/exam-ans/mooc2/exam/exam-list?courseid=1&clazzid=2'
NOTES = HOME + '/exam-ans/exam/test/examcode/examnotes?courseId=1&classId=2&examId=3'
ANSWER = HOME + EXAM_PATH + '?courseId=1&classId=2&tId=3&id=4'
PREVIEW = HOME + PREVIEW_PATH + '?courseId=1&classId=2&examRelationId=3&examRelationAnswerId=4'
OLD = ANSWER.replace('tId=3&id=4', 'tId=8&id=9')


def control(visible=True):
    return Mock(count=Mock(return_value=int(visible)), is_visible=Mock(return_value=visible))


def tab(url, *, titled=True, questions=False):
    roles = {'radio':control(), 'link':control()}
    return SimpleNamespace(url=url, is_closed=Mock(return_value=False),
                           get_by_text=Mock(return_value=control(titled)),
                           get_by_role=Mock(side_effect=lambda role, **_: roles[role]), roles=roles,
                           locator=Mock(return_value=control(questions)),
                           wait_for_timeout=Mock())


@pytest.fixture
def environment(monkeypatch):
    listing = tab(LIST)
    context = SimpleNamespace(pages=[listing])
    state = {'context':context, 'page':listing, 'exam_entry_course':COURSE, 'generation':'fixture'}
    monkeypatch.setattr(direct, '_state', state)
    monkeypatch.setattr(direct, '_run', lambda operation:operation())
    monkeypatch.setattr(direct, '_check_gates', Mock())
    monkeypatch.setattr(direct.course_extension, '_pending', None)
    return state, context, listing


def test_existing_matching_answer_preempts_native_click_and_preserves_old_run(environment):
    state, context, _ = environment
    old = ExamRun('fixture', attempt_key(OLD), state='graded')
    state['owned_exam_run'] = old
    notes = tab(NOTES)
    context.pages.extend((notes, tab(OLD, questions=True), tab(ANSWER, questions=True)))

    result = direct.enter_selected_exam(COURSE, confirm_start=True)

    assert result['status']=='exam_started' and result['readback_verified']
    assert not result['click_attempted'] and state['owned_exam_run'] is old
    notes.roles['radio'].check.assert_not_called()
    notes.roles['link'].click.assert_not_called()


@pytest.mark.parametrize('destination, error', [
    (ANSWER, None), (ANSWER, Error('Target page, context or browser has been closed')),
    (PREVIEW, TimeoutError('Fixture click timed out')),
])
def test_native_start_reconciles_the_same_exam_after_navigation(environment,destination,error):
    state, context, _ = environment
    notes = tab(NOTES)
    context.pages.append(notes)
    def transition(**_):
        if error is None:
            notes.url = destination
            notes.locator.return_value = control(True)
        else:
            notes.is_closed.return_value = True
            context.pages.append(tab(destination, titled=False, questions=True))
            raise error
    notes.roles['link'].click.side_effect = transition

    result = direct.enter_selected_exam(COURSE, confirm_start=True)

    assert result['status']=='exam_started' and result['readback_verified']
    assert result['click_attempted'] and result['clicked'] is (error is None)
    assert not result['start_outcome_pending']
    notes.roles['link'].click.assert_called_once_with(timeout=8000)
    assert direct.enter_selected_exam(COURSE, confirm_start=True)['exam_started']
    assert notes.roles['link'].click.call_count == 1


def test_unconfirmed_start_does_not_replay_or_adopt_another_exam(monkeypatch,environment):
    _, context, _ = environment
    notes = tab(NOTES)
    context.pages.extend((notes, tab(ANSWER.replace('tId=3','tId=8'), questions=True),
                          tab(ANSWER.replace('courseId=1','courseId=9'), questions=True)))
    monkeypatch.setattr(direct, 'time', SimpleNamespace(monotonic=Mock(side_effect=[0,4])))
    notes.roles['link'].click.side_effect = TimeoutError('Fixture click timed out')

    first = direct.enter_selected_exam(COURSE, confirm_start=True)
    second = direct.enter_selected_exam(COURSE, confirm_start=True)

    assert first['status']==second['status']=='exam_start_pending'
    assert first['click_attempted'] and not second['click_attempted']
    assert first['click_error_type']=='TimeoutError'
    notes.roles['link'].click.assert_called_once_with(timeout=8000)


def test_closing_instructions_waits_for_delayed_same_exam_tab(monkeypatch,environment):
    _, context, listing = environment
    notes = tab(NOTES)
    context.pages.append(notes)
    def close_notes(**_):
        notes.is_closed.return_value = True
        raise Error('Target page, context or browser has been closed')
    notes.roles['link'].click.side_effect = close_notes
    listing.wait_for_timeout.side_effect = lambda _: context.pages.append(
        tab(ANSWER, titled=False, questions=True))
    monkeypatch.setattr(direct, 'time', SimpleNamespace(monotonic=Mock(side_effect=[0,1])))

    result = direct.enter_selected_exam(COURSE, confirm_start=True)

    assert result['exam_started'] and result['click_attempted']
    listing.wait_for_timeout.assert_called_once_with(150)
    notes.roles['link'].click.assert_called_once_with(timeout=8000)


def test_exam_list_classifies_notes_open_and_pending_separately(monkeypatch,environment):
    _, context, listing = environment
    title = listing.get_by_text.return_value
    title.click.side_effect = lambda **_: context.pages.append(tab(NOTES))
    opened = direct.enter_selected_exam(COURSE)
    assert opened['status']=='exam_notes_open' and opened['confirmation_required']
    assert opened['clicked'] and not opened['exam_started']
    assert direct.enter_selected_exam(COURSE)['status']=='exam_notes_open'
    title.click.assert_called_once_with(timeout=8000)

    context.pages.pop()
    title.click.side_effect = TimeoutError('Fixture list click timed out')
    monkeypatch.setattr(direct, 'time', SimpleNamespace(monotonic=Mock(side_effect=[0,4])))
    pending = direct.enter_selected_exam(COURSE)
    assert pending['status']=='exam_list_entry_pending' and pending['click_attempted']
    assert not direct.enter_selected_exam(COURSE)['click_attempted']
    assert title.click.call_count==2
