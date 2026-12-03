"""Native overview driven only by backend snapshots; no estimated completion."""
from PyQt6.QtCore import Qt,QPropertyAnimation
from PyQt6.QtWidgets import QWidget,QFrame,QLabel,QVBoxLayout,QHBoxLayout,QGridLayout,QProgressBar,QPushButton,QLayout,QSizePolicy
from presentation import media_sync_caption,running_account_count,review_phase_caption,recovery_feedback


def text(value='',role=''):
    label=QLabel(value);label.setObjectName(role);label.setWordWrap(True);return label

def clock(seconds):
    value=max(0,int(seconds or 0));return f'{value//60:02d}:{value%60:02d}'

def courses(row):
    return next((a.get('courses',[]) for a in row.get('details',{}).get('accounts',[]) if a.get('account_id')==row.get('account_id')),[])

def state_label(row):
    feedback=recovery_feedback(row)
    if feedback:return feedback[0]
    inventory=courses(row)
    if inventory and all(c.get('status')=='completed' for c in inventory):return '课程已完成'
    return {'running':'正在学习','awaiting_review':'正在处理题目','awaiting_verification':'需要本人验证',
        'blocked':'正在检查','retrying':'正在恢复','stopped':'已暂停','completed':'课程已完成',
        'ready':'等待安排','starting':'正在启动','login_required':'等待登录'}.get(row.get('status'),'等待同步')


class AccountStrip(QFrame):
    def __init__(self,choose,open_attention):
        super().__init__();self.setObjectName('accountStrip');self.choose=choose;self.account=''
        row=QHBoxLayout(self);row.setContentsMargins(12,7,12,7);row.setSpacing(12)
        self.badge=text('—','accountBadge');self.badge.setFixedSize(44,36);self.badge.setAlignment(Qt.AlignmentFlag.AlignCenter);row.addWidget(self.badge)
        details=QVBoxLayout();details.setSpacing(5)
        self.name=QPushButton();self.name.setObjectName('textAction');self.name.clicked.connect(lambda:choose(self.account));details.addWidget(self.name)
        self.chapter=text('等待任务','muted');details.addWidget(self.chapter);row.addLayout(details,1)
        right=QVBoxLayout();right.setSpacing(6)
        self.state=text('','chip');right.addWidget(self.state,0,Qt.AlignmentFlag.AlignRight)
        self.progress=text('','muted');right.addWidget(self.progress,0,Qt.AlignmentFlag.AlignRight);row.addLayout(right)
        self.action=QPushButton()
        self.action.setObjectName('verifyAction')
        self.action.setMinimumHeight(34)
        self.action.clicked.connect(lambda:open_attention(self.account,'verify'))
        self.action.hide()
        row.addWidget(self.action)
    def update_row(self,row,feedback=None,*,connected=True):
        self.account=row['account_id']
        short=self.account.rsplit('-',1)[-1] if '-' in self.account else self.account[:4]
        self.badge.setText(short[-4:].upper())
        self.name.setText(self.account.upper()+'   '+str(row.get('username_hint') or '独立账号'))
        current=row.get('current') or {};self.chapter.setText(current.get('chapter') or state_label(row))
        self.state.setText(feedback[0] if feedback else state_label(row))
        tone='warning' if feedback else 'active' if row.get('status')=='running' else 'neutral'
        if self.state.property('tone')!=tone:
            self.state.setProperty('tone',tone)
            self.state.style().unpolish(self.state)
            self.state.style().polish(self.state)
        self.state.setAccessibleDescription(feedback[1] if feedback else '')
        known=[c['progress'] for c in courses(row) if isinstance(c.get('progress',{}).get('remaining'),(int,float))]
        self.progress.setText(f"剩余 {sum(p['remaining'] for p in known)} 个任务点" if known else '目录待核验')
        verifying=bool(feedback and feedback[2]=='verify')
        self.action.setVisible(verifying)
        self.action.setEnabled(connected)
        self.action.setText('打开验证入口' if row.get('worker_terminal') else '打开验证')
        self.action.setAccessibleName(f'{self.action.text()} · {self.account}')


class Dashboard(QWidget):
    def __init__(self,choose,open_models,handle_attention,sync):
        super().__init__();self.choose=choose;self.open_attention=handle_attention;self.strips={}
        self.attention_account='';self.attention_action=''
        self.account_synced=None;self.service_connected=None
        self.verification_accounts=()
        self.verification_actions=[]
        layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0);layout.setSpacing(15);layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        headline=QHBoxLayout();headline.addWidget(text('账号概况','sectionTitle'),1)
        self.stamp=text('等待后台同步','eyebrow');self.stamp.setWordWrap(False);headline.addWidget(self.stamp);layout.addLayout(headline)
        self.verification_bar=QFrame();self.verification_bar.setObjectName('verificationBar')
        verify_layout=QVBoxLayout(self.verification_bar);verify_layout.setContentsMargins(13,9,13,9);verify_layout.setSpacing(6)
        verify_layout.addWidget(text('本人验证','sectionTitle'))
        self.verification_grid=QGridLayout();self.verification_grid.setSpacing(7);verify_layout.addLayout(self.verification_grid)
        self.verification_bar.hide();layout.addWidget(self.verification_bar)
        stats=QHBoxLayout();stats.setSpacing(0);self.metrics=[]
        for title,note in [('独立账号','会话彼此隔离'),('活动队列','运行或处理题目'),('剩余任务点','以平台目录为准'),('需要本人','验证或账号处理')]:
            pane=QFrame();pane.setObjectName('metric');col=QVBoxLayout(pane);col.setContentsMargins(18,12,18,12)
            col.addWidget(text(title,'muted'));number=text('—','metricValue');col.addWidget(number);col.addWidget(text(note,'small'))
            self.metrics.append(number);stats.addWidget(pane)
        self.focus_grid=QGridLayout();self.focus_grid.setSpacing(16)
        self.focus=QFrame();self.focus.setObjectName('focusPanel');main=QVBoxLayout(self.focus);main.setContentsMargins(22,16,22,16);main.setSpacing(9)
        top=QHBoxLayout();top.addWidget(text('当前任务','focusEyebrow'));top.addStretch();self.focus_account=text('—','focusAccount');top.addWidget(self.focus_account);main.addLayout(top)
        self.focus_title=text('连接后显示正在执行的章节','focusTitle');main.addWidget(self.focus_title)
        self.focus_phase=text('等待任务状态','focusHint');main.addWidget(self.focus_phase)
        self.focus_action=QPushButton();self.focus_action.setObjectName('focusAction')
        self.focus_action.setMinimumHeight(42)
        self.focus_action.clicked.connect(lambda:handle_attention(self.attention_account,self.attention_action))
        self.focus_action.hide()
        main.addWidget(self.focus_action,0,Qt.AlignmentFlag.AlignLeft)
        main.addStretch()
        self.media=QWidget();self.media.setObjectName('focusMedia')
        media_layout=QVBoxLayout(self.media);media_layout.setContentsMargins(0,0,0,0);media_layout.setSpacing(7)
        info=QHBoxLayout();self.media_label=text('当前视频','focusEyebrow');info.addWidget(self.media_label);info.addStretch();self.media_time=text('— / —','mediaTime');info.addWidget(self.media_time);media_layout.addLayout(info)
        self.video=QProgressBar();self.video.setRange(0,10000);self.video.setValue(0);self.video.setTextVisible(False);self.video.setObjectName('videoMeter');media_layout.addWidget(self.video)
        self.video_animation=QPropertyAnimation(self.video,b'value',self);self.video_animation.setDuration(150)
        self.sample=text('等待网页进度','focusEyebrow');media_layout.addWidget(self.sample)
        main.addWidget(self.media);self.media.hide()
        self.health=QFrame();self.health.setObjectName('servicePanel');side=QVBoxLayout(self.health);side.setContentsMargins(22,22,22,22);side.setSpacing(12)
        side.addWidget(text('后台服务','sectionTitle'));self.backend=text('后台连接中','serviceState');side.addWidget(self.backend)
        self.model=text('模型尚未选择','muted');side.addWidget(self.model)
        self.recovery=text('发生问题时按账号独立处理','muted');side.addWidget(self.recovery);side.addStretch()
        configure=QPushButton('选择模型服务');configure.setObjectName('textAction');configure.clicked.connect(open_models);side.addWidget(configure)
        self.sync_action=QPushButton('立即重新同步')
        self.sync_action.setMinimumHeight(42);self.sync_action.clicked.connect(sync)
        self.sync_action.hide();side.addWidget(self.sync_action)
        self.focus_grid.addWidget(self.focus,0,0);self.focus_grid.addWidget(self.health,0,1);self.focus_grid.setColumnStretch(0,3);self.focus_grid.setColumnStretch(1,2)
        layout.addLayout(self.focus_grid)
        layout.addLayout(stats)
        title=QHBoxLayout();title.addWidget(text('账号动态','sectionTitle'));title.addStretch();cadence=text('播放进度实时推送 · 任务状态定期核验','small');cadence.setWordWrap(False);title.addWidget(cadence);layout.addLayout(title)
        roster=QFrame();roster.setObjectName('accountRoster')
        self.account_box=QVBoxLayout(roster);self.account_box.setContentsMargins(0,0,0,0);self.account_box.setSpacing(0)
        layout.addWidget(roster)
        self.empty=text('添加账号后显示任务与验证状态。','muted');self.empty.setMargin(14);self.account_box.addWidget(self.empty)
        layout.addStretch();layout.addWidget(text('StudyFlow  /  学程     ·     仅供学习用途，严禁用于刷课','footer'))

    def resizeEvent(self,event):
        compact=self.width()<700
        self.verification_bar.setVisible(bool(self.verification_accounts) and self.width()<875)
        if compact!=getattr(self,'compact',None):
            self.compact=compact;self.focus_grid.removeWidget(self.health);self.focus_grid.removeWidget(self.focus)
            self.focus_grid.addWidget(self.focus,0,0,1,2 if compact else 1)
            self.focus_grid.addWidget(self.health,1 if compact else 0,0 if compact else 1,1,2 if compact else 1)
            self.focus_grid.invalidate();self.layout().activate();self.updateGeometry()
        super().resizeEvent(event)

    def update_verification_actions(self, rows, feedback):
        accounts=tuple((aid,bool(row.get('worker_terminal'))) for aid,row in rows.items()
                       if feedback.get(aid) and feedback[aid][2]=='verify')
        if accounts!=self.verification_accounts:
            self.verification_accounts=accounts
            for button in self.verification_actions:
                self.verification_grid.removeWidget(button);button.deleteLater()
            self.verification_actions=[]
            for i,(aid,terminal) in enumerate(accounts):
                title=aid.rsplit('-',1)[-1]
                button=QPushButton(f"{title} · "+('打开验证入口' if terminal else '打开验证'))
                button.setObjectName('verifyAction');button.setMinimumHeight(36)
                button.setAccessibleName(f'{aid} · 打开验证')
                button.clicked.connect(lambda _, a=aid:self.open_attention(a,'verify'))
                self.verification_grid.addWidget(button,i//3,i%3,Qt.AlignmentFlag.AlignLeft)
                self.verification_actions.append(button)
        for button in self.verification_actions:button.setEnabled(self.account_synced is not False)
        self.verification_bar.setVisible(bool(accounts) and self.width()<875)

    def show_connection(self, *, account=None, service=None):
        if account is not None:
            self.account_synced=account
            self.stamp.setText('最近同步  '+__import__('time').strftime('%H:%M:%S') if account else '状态未同步 · 显示上次记录')
        if service is not None:
            self.service_connected=service
            self.backend.setText('后台已连接' if service else '后台状态待重新同步')
            self.backend.setProperty('tone','active' if service else 'warning')
            self.backend.style().unpolish(self.backend)
            self.backend.style().polish(self.backend)
        self.sync_action.setVisible(self.account_synced is False or self.service_connected is False)

    def update_snapshot(self,rows,selected,service=None):
        from chaoxing_learning_mcp.application_service import requires_account_action
        values=list(rows.values());known=[];unknown=0
        jobs={job['account_id']:job for job in (service or {}).get('jobs',[])}
        feedback={aid:recovery_feedback(row,jobs.get(aid)) for aid,row in rows.items()}
        self.update_verification_actions(rows,feedback)
        for row in values:
            for course in courses(row):
                remaining=course.get('progress',{}).get('remaining')
                if isinstance(remaining,(int,float)):known.append(remaining)
                else:unknown+=1
        numbers=[str(len(values)),str(running_account_count(values)),
            (('≥ ' if unknown else '')+str(sum(known))) if known else '—',str(sum(requires_account_action(r) for r in values))]
        for widget,value in zip(self.metrics,numbers):widget.setText(value)
        self.empty.setVisible(not values)
        for aid in list(self.strips):
            if aid not in rows:self.strips.pop(aid).deleteLater()
        for row in values:
            aid=row['account_id']
            if aid not in self.strips:
                self.strips[aid]=AccountStrip(self.choose,self.open_attention);self.account_box.addWidget(self.strips[aid])
            self.strips[aid].update_row(row,feedback.get(aid),connected=self.account_synced is not False)
        row=rows.get(selected) or next((r for r in values if r.get('status')=='running'),values[0] if values else {})
        current=row.get('current') or {}
        account=row.get('account_id','')
        issue=feedback.get(account)
        self.focus_account.setText(account.upper() or '等待选择')
        self.focus_title.setText(current.get('chapter') or (state_label(row) if row else '选择账号'))
        phase=review_phase_caption(jobs.get(account),include_failed=row.get('status')=='awaiting_review')
        self.focus_phase.setText(issue[1] if issue else phase or state_label(row))
        self.attention_account=account
        self.attention_action=issue[2] if issue else ''
        if issue:
            self.focus_action.setText({'verify':'打开验证入口' if row.get('worker_terminal') else '打开验证网页',
                'logs':'查看运行记录','review':'查看待复核题目'}[issue[2]])
        self.focus_action.setVisible(bool(issue))
        self.focus_action.setEnabled(bool(account) and self.account_synced is not False)
        self.update_media(current)
        if service:
            model=service.get('model',{})
            self.model.setText('当前模型\n'+model.get('provider','')+' / '+model.get('model','') if model.get('configured') else '模型尚未选择')
            running=[job for job in jobs.values() if job['state']=='running']
            recovering=sum(job.get('operation')=='recover' for job in running)
            waiting=sum((job.get('automatic_retry') or {}).get('state')=='scheduled' for job in jobs.values())
            self.recovery.setText(f'后台任务 {len(running)} 个 · 恢复 {recovering} 个 · 等待重试 {waiting} 个')

    def update_media(self,current,smooth=False):
        sample=current.get('sample') or {};media=current.get('media_progress') or {}
        self.media.setVisible(bool(sample))
        self.media_label.setText(f"当前视频 {media.get('next_video_number',1)} / {media.get('required_video_count',1)}" if sample else '当前任务')
        duration=sample.get('duration') or 0;position=sample.get('current_time') or 0
        self.media_time.setText(clock(position)+' / '+clock(duration) if duration else '暂无视频')
        target=min(10000,int(position/duration*10000)) if duration else 0
        if target!=getattr(self,'media_target',None):
            self.media_target=target;self.video_animation.stop()
            if smooth and not sample.get('paused') and target>self.video.value():
                self.video_animation.setStartValue(self.video.value());self.video_animation.setEndValue(target);self.video_animation.start()
            else:self.video.setValue(target)
        age=current.get('sample_age_seconds');source=current.get('sample_source')
        age_text=media_sync_caption(current)
        self.sample.setText(f"{age_text}  ·  {sample.get('playback_rate','—')} 倍速  ·  视频进度不代表平台完成" if sample else '课程完成以平台目录核验为准')
