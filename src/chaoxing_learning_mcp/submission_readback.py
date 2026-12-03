"""Recover an idle chapter submission by exact, read-only platform evidence."""
import queue
import re
from urllib.parse import parse_qs, urlparse


def _read_probe_result(d,record,timeout):
    try:ok,result=record['done'].get(timeout=timeout)
    except queue.Empty:return {'recovered':False,'reason':'READBACK_PENDING','submission_replayed':False}
    d._state.pop('chapter_readback_probe',None)
    if not ok:
        from .runtime_resilience import classify
        return {'recovered':False,'error_type':type(result).__name__,
                'reason':'GRADING_READ_TRANSIENT' if classify(result) else 'GRADING_READBACK_REJECTED',
                'submission_replayed':False}
    return result

def _pre_submit_aborted(d, pending):
    if pending.get('pre_submit_aborted') is True:return True
    # Upgrade an older in-memory plan which predates the explicit marker. The
    # caller also requires an idle healthy owner, no dispatched submission and
    # a fresh exact ungraded scene before releasing anything.
    writes=[x for x in d._LOG if x.get('stage') in ('submit_click','submit_confirm','grading_wait')]
    return bool(pending.get('released') is True and writes and
                writes[-1].get('stage')=='submit_click' and writes[-1].get('outcome')=='aborted')

def _mixed_receipt_failure(e, pending, tab_id, browser_id, url, html):
    """Match an awaiting-grading receipt without treating it as a score."""
    expected = pending['observation']
    questions = expected['questions']
    if not pending.get('released') or not any(q['type_hint'] == 'short_answer' for q in questions):
        return 'MIXED_PLAN_NOT_RELEASED'
    params = {key.lower(): values for key, values in parse_qs(urlparse(url).query).items()}
    if e.canonical_quiz_identity(params) != e.canonical_quiz_identity(expected['identity']):
        return 'MIXED_RECEIPT_IDENTITY_CHANGED'
    soup = e._check(tab_id, browser_id, url, html)
    e.decode_observed_font(soup)
    blocks = soup.select('div.singleQuesId[data]')
    if len(blocks) != len(questions):
        return 'MIXED_RECEIPT_QUESTION_COUNT_CHANGED'
    compact = lambda value: re.sub(r'[\s\u200b\ufeff]+', '', value)
    for index, (block, question, reviewed) in enumerate(zip(blocks, questions, pending['answers'], strict=True), 1):
        title = block.select_one('.Zy_TItle .fontLabel')
        answer = block.select_one('.myAnswer .answerCon')
        if answer is None and question['type_hint']=='short_answer':
            answers=block.select('.myAnswerBx + .myAllAnswerBx')
            answer=answers[0] if len(answers)==1 else None
        if str(block['data']) != question['question_id'] or title is None:
            return f'MIXED_RECEIPT_QUESTION_ID_CHANGED_{index}'
        if compact(title.get_text(' ', strip=True)) != compact(question['question']):
            return f'MIXED_RECEIPT_QUESTION_TEXT_CHANGED_{index}'
        if answer is None:
            return f'MIXED_RECEIPT_ANSWER_MISSING_{index}'
        selected = compact(answer.get_text(' ', strip=True))
        if question['type_hint'] == 'true_false':
            selected = {'对':'A', '正确':'A', '错':'B', '错误':'B'}.get(selected, selected)
        if selected != compact(reviewed):
            return f'MIXED_RECEIPT_ANSWER_CHANGED_{index}'
    return None

def recover_chapter_submission_readback(account_id:str):
    from . import course_direct as d,course_extension as e
    with d._operation_lock:
        if d._state.get('account_id')!=account_id:raise ValueError('ACCOUNT_ID_MISMATCH')
        pending=e._pending
        record=d._state.get('chapter_readback_probe')
        if record:
            if (record['account_id']!=account_id or record['generation']!=d._state.get('generation')
                    or pending is not None and record['pending'] is not pending):
                return {'recovered':False,'reason':'READBACK_PLAN_CHANGED','submission_replayed':False}
            # The late probe may have retired its plan. Consume its receipt
            # before checking submit flags, without enqueuing another probe.
            return _read_probe_result(d,record,0)
        if (pending and _pre_submit_aborted(d,pending)
                and not d._worker_failed and not d._state.get('submit_attempted')):
            if d._jobs.unfinished_tasks:
                return {'recovered':False,'reason':'ORIGINAL_OWNER_NOT_IDLE','submission_replayed':False}
            fresh=d.observe_chapter_quiz()
            expected=pending['observation']
            if (fresh.get('graded') or fresh.get('content_token')!=expected.get('content_token')
                    or fresh.get('page_url')!=expected.get('page_url') or e._pending is not pending):
                return {'recovered':False,'reason':'PRE_SUBMIT_SCENE_CHANGED','submission_replayed':False}
            key=tuple(q['fingerprint'] for q in expected['questions'])
            attempts=d._state.setdefault('pre_submit_recoveries',set())
            if key in attempts:
                return {'recovered':False,'reason':'PRE_SUBMIT_RECOVERY_EXHAUSTED','submission_replayed':False}
            attempts.add(key);e._pending=None
            return {'recovered':False,'safe_to_review_again':True,'question_fingerprints':list(key),
                    'reason':'PRE_SUBMIT_ABORT_CONFIRMED','submission_replayed':False}
        if not d._state.get('submit_attempted') or not pending:
            return {'recovered':False,'reason':'NO_TIMED_OUT_SUBMISSION','submission_replayed':False}
        if not d._worker or not d._worker.is_alive() or d._jobs.unfinished_tasks:
            return {'recovered':False,'reason':'ORIGINAL_OWNER_NOT_IDLE','submission_replayed':False}
        plan_id=pending['plan_id'];done=queue.Queue(maxsize=1)
        record={'account_id':account_id,'generation':d._state.get('generation'),'pending':pending,'done':done}
        d._state['chapter_readback_probe']=record
        def probe():
            if e._pending is not pending:raise ValueError('SUBMISSION_PLAN_CHANGED')
            page=d._state.get('page')
            if page is None or page.is_closed():raise ValueError('ORIGINAL_PAGE_NOT_AVAILABLE')
            frames=[f for f in page.frames if not f.is_detached() and
                    (f.url==d._state.get('frame') or any(h in f.url for h in d.QUIZ_FRAME_HINTS))]
            if len(frames)!=1:raise ValueError('GRADING_FRAME_AMBIGUOUS')
            frame=frames[0]
            html,url=frame.content(),frame.url
            tab_id='direct:'+account_id
            questions=(pending.get('observation') or {}).get('questions') or []
            if not d._worker_failed and any(q.get('type_hint')=='short_answer' for q in questions):
                receipt=[node for node in frame.get_by_text('待批阅', exact=True).all() if node.is_visible()]
                edit=[node for node in frame.get_by_text('修改答案', exact=True).all() if node.is_visible()]
                if len(receipt)==1 and len(edit)==1:
                    failure=_mixed_receipt_failure(e,pending,tab_id,d._BROWSER_ID,url,html)
                    if failure:
                        return {'recovered':False,'reason':failure,'submission_replayed':False}
                    e._pending=None
                    d._state['submit_attempted']=False
                    return {'recovered':True,'submission_accepted':True,'grading_pending':True,
                            'submission_replayed':False,'browser_restarted':False}
            # confirm_course_quiz checks the released plan, account/browser binding,
            # complete quiz identity, question IDs and actual per-question grades.
            result=e.confirm_course_quiz(plan_id,tab_id,d._BROWSER_ID,url,html)
            if not result.get('grading_complete'):return {'recovered':False,'reason':'GRADING_PENDING','submission_replayed':False}
            d._state['submit_attempted']=False
            d._worker_failed=False
            # The released current-run plan and submit flag prove provenance.
            # A timed-out caller never reached its ordinary report registration.
            d._report_quiz(url,result,submitted=True)
            return {'recovered':True,'grading':result,'submission_replayed':False,'browser_restarted':False}
        d._jobs.put((probe,(),{},done))
        return _read_probe_result(d,record,12)
