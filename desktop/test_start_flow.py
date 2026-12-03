import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from unittest.mock import Mock
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import Qt
from app import Window

_app=QApplication.instance() or QApplication([])


def test_exam_entry_continues_after_workspace_start_and_ignores_old_course(monkeypatch):
    w=Window();w.timer.stop();w.adapter=Mock();w.task=Mock();w.selected=lambda:'a'
    w.exam_requested_course['a']='chosen'
    callbacks=[]
    monkeypatch.setattr('app.QTimer.singleShot',lambda ms,fn:callbacks.append(fn))
    w.done('考试入口:a',{'ok':False,'error_code':'ACCOUNT_STARTING','course':'chosen'})
    assert '自动打开' in w.exam_info.text()
    callbacks.pop()();key,fn=w.task.call_args.args;fn()
    w.adapter.route.assert_called_once_with('a','open_course_exam',course_name='chosen')
    w.task.reset_mock();w.exam_requested_course['a']='new'
    w.continue_exam_entry('a','chosen');w.task.assert_not_called()
    w.exit_requested=True;w.close()


def test_failed_external_exam_job_does_not_keep_showing_running_phase():
    w=Window();w.timer.stop();w.application=Mock();w.task=Mock();w.selected=lambda:'a'
    job={'id':'j','account_id':'a','operation':'exam_fill','state':'failed','error':'WORKER_TOOL_FAILED',
         'progress':{'account_id':'a','run_id':'r','phase':'分组检索与求解','state':'ready','total':85,'saved_count':1}}
    w.done('后台服务',{'jobs':[job],'events':[],'model':{}})
    assert '处理失败' in w.exam_info.text()
    w.exam_progress({'account_id':'a','run_id':'r','state':'ready','total':85,'saved_count':1})
    assert '处理失败' in w.exam_info.text() and '分组检索与求解' not in w.exam_info.text()
    assert w.exam_progress_bar.value()==1
    w.exit_requested=True;w.close()

def test_summary_and_dashboard_count_reviewing_accounts_consistently():
    w=Window();w.timer.stop();w.task=Mock()
    rows=[{'account_id':'playing','status':'running','current':{}},
          {'account_id':'reviewing','status':'awaiting_review','current':{}},
          {'account_id':'paused','status':'stopped','current':{}}]
    for status,expected in [('awaiting_review','2'),('stopped','1'),('running','2')]:
        rows[1]['status']=status
        w.done('status',{'accounts':rows})
        assert ('运行 '+expected) in w.summary.text()
        assert w.dashboard.metrics[1].text()==expected
    w.exit_requested=True;w.close()


def test_account_feedback_is_scoped_and_retires_after_fresh_playback():
    import time
    w=Window();w.timer.stop();w.task=Mock()
    rows=[{'account_id':'one','status':'blocked','current':{}},
          {'account_id':'two','status':'running','current':{}}]
    w.done('status',{'accounts':rows});w.selected=lambda:'one'
    w.set_account_feedback('one','one：原故障等待核验')
    w.update_actions();assert '原故障' in w.account_feedback.text()
    w.selected=lambda:'two';w.update_actions()
    assert '原故障' not in w.account_feedback.text()
    w.selected=lambda:'one';w.update_actions()
    assert '原故障' in w.account_feedback.text()
    w.rows['one']={**rows[0],'status':'running','current':{
        'sample_observed_monotonic':time.monotonic()+1,
        'sample':{'paused':False,'ended':False,'current_time':10}}}
    w.update_actions()
    assert '当前正在学习' in w.account_feedback.text() and 'one' not in w.account_feedback_records
    w.exit_requested=True;w.close()


def test_review_phase_is_visible_in_account_and_overview_without_mutating_exam_progress():
    import time
    w=Window();w.timer.stop();w.adapter=Mock();w.task=Mock();w.application=Mock();w.exam_progress=Mock()
    row={'account_id':'a','status':'awaiting_review','current':{'chapter':'Current chapter'}}
    w.done('status',{'accounts':[row]})
    job={'id':'review','account_id':'a','state':'running','operation':'review',
         'started_at':time.time()-10,'progress':{'account_id':'a','phase':'提交并回读平台结果',
         'phase_started_at':time.time()-3,'answers':['A']}}
    w.done('后台服务',{'jobs':[job],'events':[],'model':{}})
    assert '提交并回读' in w.account_summary.text() and '作答选项：A' in w.dashboard.focus_phase.text()
    w.exam_progress.assert_not_called()
    job.update(state='failed',error='NEEDS_EVIDENCE_OR_REVIEW')
    w.done('后台服务',{'jobs':[job],'events':[],'model':{}})
    assert '待补充题目依据' in w.account_summary.text() and '尚未提交' in w.dashboard.focus_phase.text()
    w.done('status',{'accounts':[{**row,'status':'running'}]})
    assert '待补充题目依据' not in w.account_summary.text() and '尚未提交' not in w.dashboard.focus_phase.text()
    w.exit_requested=True;w.close()


def test_retry_caption_explains_wait_and_exhaustion_without_hiding_failure():
    import time
    from presentation import review_phase_caption
    job={'operation':'review','state':'failed','error':'MODEL_TRANSPORT_RETRYABLE',
         'automatic_retry':{'state':'scheduled','due_at':time.time()+15,'attempts':1,'limit':3}}
    assert '自动重试（2/3）' in review_phase_caption(job,True)
    assert review_phase_caption(job,False)==''
    job['automatic_retry']['state']='exhausted'
    assert '仅当前账号等待' in review_phase_caption(job,True)


def test_queued_poll_after_close_never_submits_to_shutdown_executor():
    w=Window();w.timer.stop();w.adapter=Mock();w.exit_requested=True;w.close()
    fn=Mock();w.task('late',fn);w.poll();_app.processEvents()
    fn.assert_not_called();w.adapter.snapshot.assert_not_called()
    assert not w.busy


def test_external_exam_progress_shows_verified_count_and_pending_question():
    w=Window();w.timer.stop();w.selected=lambda:'fixture'
    w.done('考试进度:fixture',{'progress':{'total':85,'saved_count':2,'state':'ready',
        'next_question_number':3,'next_question':'当前待核验题','review_ready':False}})
    assert w.exam_progress_bar.maximum()==85
    assert w.exam_progress_bar.value()==2
    assert '第 3 题' in w.exam_info.text() and '当前待核验题' in w.exam_info.text()
    w.exam_progress({'account_id':'fixture','total':85,'saved_count':2,'questions':[
        {'number':1,'question':'完整题干','options':[{'letter':'A','text':'完整选项'}],
         'answer':'A','status':'已暂存并回读','basis':'核验依据','sources':['https://example.org/evidence'],'used_web_search':True}]})
    assert w.exam_answers.item(0,2).text()=='A'
    assert '完整选项' in w.exam_answer_detail.toPlainText()
    assert 'https://example.org/evidence' in w.exam_answer_detail.toPlainText()
    w.done('考试进度:other',{'progress':{'total':10,'saved_count':9}})
    assert w.exam_progress_bar.value()==2
    w.exit_requested=True;w.close()


def test_course_selection_requires_explicit_start_and_routes_only_selected_courses():
    app=QApplication.instance() or QApplication([])
    w=Window();w.timer.stop();w.adapter=Mock();w.selected=lambda:'fixture'
    w.course_lists['fixture']=['课程甲','课程乙'];w.render_courses()
    assert not w.start_queue_button.isEnabled()
    w.course_list.item(1).setCheckState(Qt.CheckState.Checked)
    assert w.start_queue_button.isEnabled() and '1门' in w.start_queue_button.text().replace(' ','')
    w.adapter.call.assert_not_called()
    w.adapter.call.return_value={'ok':True,'results':[{'account_id':'fixture','status':'starting'}]}
    def task(key,fn):
        w.busy.add(key);fn()
    w.task=task;w.start_queue_button.click()
    tool,args=w.adapter.call.call_args.args
    assert tool=='start_parallel_learning_batches'
    assert args['accounts']==[{'account_id':'fixture','courses':['课程乙']}]
    assert not w.start_queue_button.isEnabled()
    w.exit_requested=True;w.close()


def test_starting_queue_inherits_existing_supervisor_mode_and_rate():
    w=Window();w.timer.stop();w.adapter=Mock();w.selected=lambda:'fixture'
    w.adapter.snapshot.return_value={'supervisor_available':True,'browser_mode':'minimized','requested_rate':1.25}
    w.adapter.call.return_value={'ok':True,'results':[{'account_id':'fixture','status':'starting'}]}
    w.queue_drafts['fixture']=['课程甲']
    w.queue_mode.setCurrentIndex(w.queue_mode.findData('headless'))
    w.queue_rate.setCurrentIndex(w.queue_rate.findData(1))
    w.task=lambda key,fn:fn()
    w.start_queue()
    args=w.adapter.call.call_args.args[1]
    assert args['browser_mode']=='minimized' and args['rate']==1.25
    w.exit_requested=True;w.close()


def test_apply_browser_mode_switches_headless_and_headed_without_relaunching_queue():
    w=Window();w.timer.stop();w.adapter=Mock();w.selected=lambda:'fixture'
    w.adapter.route.side_effect=[
        {'running':True,'browser_mode':'headless'},
        {'ok':True,'browser_replaced':True,'course_automation_continues':True},
    ]
    w.queue_mode.setCurrentIndex(w.queue_mode.findData('minimized'))
    w.task=lambda key,fn:w.done(key,fn());w.poll=Mock()
    w.apply_browser_mode()
    assert [call.args[1] for call in w.adapter.route.call_args_list]==[
        'browser_status','open_account_browser']
    assert w.account_modes['fixture']=='minimized'
    w.exit_requested=True;w.close()


def test_apply_headless_mode_uses_live_browser_handoff():
    w=Window();w.timer.stop();w.adapter=Mock();w.selected=lambda:'fixture'
    w.adapter.route.side_effect=[
        {'running':True,'browser_mode':'minimized'},
        {'ok':True,'browser_replaced':True,'course_automation_continues':True},
    ]
    w.queue_mode.setCurrentIndex(w.queue_mode.findData('headless'))
    w.task=lambda key,fn:w.done(key,fn());w.poll=Mock()
    w.apply_browser_mode()
    assert [call.args[1] for call in w.adapter.route.call_args_list]==[
        'browser_status','return_account_to_background']
    assert w.account_modes['fixture']=='headless'
    w.exit_requested=True;w.close()


def test_failures_remain_visible_and_duplicate_browser_clicks_are_disabled():
    w=Window();w.timer.stop();w.adapter=Mock();w.selected=lambda:'fixture'
    w.poll=Mock()
    w.done('启动队列:fixture',{'ok':False,'results':[{'error_code':'EXISTING_QUEUE_CONFLICT'}]})
    assert '尚未启动' in w.queue_hint.text()
    w.failed('启动账号:fixture','BROWSER_RECOVERY_STATE_INVALID')
    assert 'IndexError' in w.account_feedback.text()
    w.done('启动账号:fixture',{'ok':False,'error_code':'CLOSED_BROWSER_REQUIRES_OUTCOME_REVIEW'})
    assert '待确认提交' in w.account_feedback.text()
    w.busy.add('启动账号:fixture');w.update_actions()
    protected=[w.account_toggle,*[b for b in w.account_actions if b.text()=='显示学习网页']]
    assert len(protected)==2 and all(not b.isEnabled() for b in protected)
    w.busy.clear();w.done('启动账号:fixture',{'ok':True,'browser_replaced':False})
    assert '浏览器已连接' in w.account_feedback.text()
    w.done('启动队列:fixture',{'ok':True,'results':[{'account_id':'fixture','status':'reused','worker_status':'stopped'}]})
    assert '已暂停' in w.queue_hint.text()
    w.exit_requested=True;w.close()


def test_verification_replaces_mode_switch_for_blocked_account(monkeypatch):
    w=Window();w.timer.stop();w.adapter=Mock();w.task=Mock()
    w.done('status',{'accounts':[{'account_id':'blocked','status':'blocked',
        'worker_terminal':True,'error_code':'VERIFICATION_REQUIRED'}]})
    assert not w.browser_mode_button.isEnabled()
    assert '验证' in w.queue_browser_status.text()
    entry=Mock(return_value=True)
    monkeypatch.setattr('app.QDesktopServices.openUrl',entry)
    w.queue_browser_open.click()
    entry.assert_called_once()
    assert not any(call.args[0]=='切换浏览器模式:blocked' for call in w.task.call_args_list)
    w.exit_requested=True;w.close()


def test_current_browser_mode_and_draft_stay_with_each_account():
    w=Window();w.timer.stop();w.adapter=Mock();w.task=Mock()
    w.done('status',{'accounts':[{'account_id':aid,'status':'ready','browser_mode':mode}
        for aid,mode in [('first','headless'),('second','minimized')]]})
    w.done('浏览器状态:first',{'running':True,'browser_mode':'headless'})
    w.done('浏览器状态:second',{'running':True,'browser_mode':'minimized'})
    w.select_dashboard_account('first')
    w.queue_mode.setCurrentIndex(w.queue_mode.findData('minimized'))
    w.select_dashboard_account('second')
    assert '当前：有头' in w.queue_browser_status.text()
    assert not w.browser_mode_button.isEnabled()
    w.select_dashboard_account('first')
    assert '当前：无头' in w.queue_browser_status.text()
    assert w.browser_mode_button.isEnabled()
    assert w.queue_mode.currentData()=='minimized'
    w.exit_requested=True;w.close()


def test_late_browser_status_cannot_overwrite_completed_switch_or_other_account():
    w=Window();w.timer.stop();w.adapter=Mock();w.task=Mock()
    w.done('status',{'accounts':[{'account_id':aid,'status':'ready'} for aid in ('first','second')]})
    w.done('浏览器状态:first',{'running':True,'browser_mode':'headless'})
    w.done('浏览器状态:second',{'running':True,'browser_mode':'headless'})
    w.queue_mode.setCurrentIndex(w.queue_mode.findData('minimized'))
    w.apply_browser_mode()
    w.select_dashboard_account('second')
    w.done('切换浏览器模式:first',{'ok':True,'browser_mode':'minimized','course_automation_continues':False})
    w.done('浏览器状态:first',{'running':False,'browser_mode':'headless','_requested_at':0})
    assert w.browser_live['first'] and w.browser_modes['first']=='minimized'
    assert '当前：无头' in w.queue_browser_status.text()
    assert '学习任务继续' not in w.account_feedback_records['first'][0]
    w.exit_requested=True;w.close()


def test_preview_uses_account_page_in_both_browser_modes(monkeypatch):
    monkeypatch.setattr('app.QMessageBox.information',Mock())
    w=Window();w.timer.stop();w.adapter=Mock();w.task=Mock()
    w.done('status',{'accounts':[{'account_id':'sample','status':'ready'}]})
    for mode in ('headless','minimized'):
        w.done('浏览器状态:sample',{'running':True,'browser_mode':mode})
        w.task.reset_mock();w.preview_browser()
        key,work=w.task.call_args.args
        assert key=='浏览器预览:sample'
        work()
        w.adapter.route.assert_called_with('sample','read_owned_browser_view')
        w.browser_views['sample'][0].close()
    w.exit_requested=True;w.close()


def test_disconnected_course_browser_connects_in_selected_mode_without_starting_learning():
    w=Window();w.timer.stop();w.adapter=Mock();w.task=Mock()
    w.done('status',{'accounts':[{'account_id':'sample','status':'ready'}]})
    w.done('浏览器状态:sample',{'running':False})
    for mode in ('headless','minimized'):
        w.queue_mode.setCurrentIndex(w.queue_mode.findData(mode))
        assert w.queue_browser_open.text()=='连接账号'
        w.adapter.call.return_value={'status':'starting','browser_started':False}
        w.queue_browser_open.click()
        key,work=w.task.call_args.args
        assert key=='启动账号:sample'
        w.done(key,work())
        w.adapter.call.assert_called_with('start_account_workspace',{'account_id':'sample','browser_mode':mode})
        assert not w.browser_live['sample']
        assert '正在核验' in w.account_feedback.text()
    w.exit_requested=True;w.close()


def test_dashboard_poll_leaves_active_playback_browser_alone():
    w=Window();w.timer.stop();w.adapter=Mock();jobs={}
    w.task=lambda key,work:jobs.setdefault(key,work)
    w.done('status',{'accounts':[{'account_id':'playing','status':'running'},
        {'account_id':'pending','status':'ready'}]})
    w.poll()
    assert '考试进度:playing' not in jobs
    jobs['课程清单:playing']()
    w.adapter.route.assert_called_once_with('playing','list_courses',cached_only=True)
    w.exam_intents['pending']={'waiting':True}
    w.browser_live['pending']=True
    jobs.clear();w.poll();jobs['考试进度:pending']()
    w.adapter.route.assert_called_with('pending','owned_exam_finish_status',refresh=True)
    assert '考试进度:playing' not in jobs
    w.exit_requested=True;w.close()


def test_media_burst_keeps_latest_sample_and_preserves_transition():
    from threading import Thread
    w=Window();w.timer.stop();w.update_media=Mock()
    def send():
        w.queue_media({'account_id':'a','current':None})
        for sample in range(500):
            w.queue_media({'account_id':'a','current':{'sample':sample}})
        w.queue_media({'account_id':'b','current':{'sample':1}})
    producer=Thread(target=send);producer.start();producer.join(timeout=2)
    assert not producer.is_alive()
    _app.processEvents()
    assert [{k:v for k,v in call.args[0].items() if k!='_received_at'} for call in w.update_media.call_args_list]==[
        {'account_id':'a','current':None},{'account_id':'a','current':{'sample':499}},
        {'account_id':'b','current':{'sample':1}}]
    w.exit_requested=True;w.close()


def test_desktop_reconnect_reads_automation_preferences_without_writing():
    w=Window();w.timer.stop();w.application=Mock()
    w.task=Mock()
    w.apply_preferences({'auto_review':True})
    w.done('后台服务',{'backend_pid':10,'jobs':[],'auto_review':True,'cache_only':True})
    assert w.auto.isChecked() and w.review_mode.currentIndex()==1
    assert not any(call.args[0]=='自动处理设置' for call in w.task.call_args_list)
    w.exit_requested=True;w.close()


def test_backend_owns_deferred_submission_readback(monkeypatch):
    w=Window();w.timer.stop();w.application=Mock()
    timer=Mock();monkeypatch.setattr('app.QTimer.singleShot',timer)
    w.done('自动故障处理:fixture',{'recovery_kind':'submission_readback','deferred':True,'reason':'GRADING_PENDING'})
    timer.assert_not_called()
    w.exit_requested=True;w.close()
