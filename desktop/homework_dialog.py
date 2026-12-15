"""Native assignment review, with a separate explicit final action."""
from PyQt6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QComboBox,QPushButton,
    QPlainTextEdit,QMessageBox,QFileDialog,QScrollArea)
from PyQt6.QtCore import Qt,QTimer
from PyQt6.QtGui import QPixmap
import base64,requests

def show_homework(w,course,title):
    aid=w.selected()

    if not aid or not course or not w.adapter:
        QMessageBox.information(w,'课程作业','请先选择账号并读取课程。')
        return
    d=QDialog(w)
    d.setWindowTitle(f'课程作业 · {course} · {aid}')
    d.resize(780,620)
    layout=QVBoxLayout(d)
    status=QLabel()
    status.setWordWrap(True)
    status.setTextFormat(Qt.TextFormat.PlainText)
    layout.addWidget(status)
    items=QComboBox()
    items.setAccessibleName('课程作业')
    layout.addWidget(items)
    questions=QComboBox()
    questions.setAccessibleName('题号与填写状态')
    layout.addWidget(questions)
    display=QLabel()
    display.setTextFormat(Qt.TextFormat.PlainText)
    display.setWordWrap(True)
    scroll=QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setWidget(display)
    layout.addWidget(scroll,1)
    answer=QPlainTextEdit()
    answer.setPlaceholderText('在这里编辑答案，点击填写后写入学习通网页')
    answer.setAccessibleName('本题答案')
    layout.addWidget(answer,1)
    bar=QHBoxLayout()
    layout.addLayout(bar)
    state={}
    def call(action,**kw):
        return w.adapter.call('desktop_account_tool',dict(account_id=aid,tool_name='homework_workflow',
            arguments=dict(action=action,session=state.get('session',''),work_id=kw.pop('wid',state.get('work_id','')),**kw)))
    def run(fn,done):
        d.setEnabled(False)
        status.setText('处理中，请稍候…')
        future=w.pool.submit(fn)
        def poll():
            if not future.done():QTimer.singleShot(100,poll);return
            d.setEnabled(True)
            try:
                status.setText('请核对网页中的题号、答案和图片。')
                done(future.result())
            except Exception as exc:status.setText('操作未确认，请检查网页。若已点提交，请先核验结果。 '+str(exc)[:120])
        QTimer.singleShot(100,poll)
    def current():
        return questions.currentData()
    def remember():
        if current() and not answer.isReadOnly():
            questions.setItemData(questions.currentIndex(),{**current(),'draft':answer.toPlainText()})
    answer.textChanged.connect(remember)
    def show():
        q=current()
        answer.blockSignals(True)
        answer.setPlainText(q.get('draft',q['answer']) if q else '')
        answer.blockSignals(False)
        answer.setReadOnly(bool(q and q['answer']))
        display.setText(q['text'] if q else '')
        if q and q['images']:
            run(lambda:call('image',answers={q['id']:{}}),preview)
    def preview(data):
        pix=QPixmap()
        pix.loadFromData(base64.b64decode(data['png']))
        display.setPixmap(pix.scaledToWidth(max(300,scroll.width()-30),Qt.TransformationMode.SmoothTransformation))
    def loaded(data):
        state.update(data)
        for r in data['items']:items.addItem(r['title']+' · '+r['status'],r)
        status.setText('选择待交作业后点击读取题目。' if items.count() else '暂无作业')
        matches=[i for i,r in enumerate(data['items']) if r['title']==title]
        items.setCurrentIndex(matches[0] if len(matches)==1 else -1)
        if len(matches)!=1:status.setText('未唯一匹配所选标题，请核对当前列表。')
    def render(data):
        idx=questions.currentIndex() if state.get('work_id')==data['work_id'] else 0
        drafts={questions.itemData(i)['id']:questions.itemData(i).get('draft') for i in range(questions.count())}
        for q in data['questions']:
            if not q['answer'] and drafts.get(q['id']):q['draft']=drafts[q['id']]
        state.update(data)
        questions.blockSignals(True)
        questions.clear()
        for n,q in enumerate(data['questions'],1):
            questions.addItem(f"第 {n} 题 · "+('已填写' if q['answer'] or q['attachments'] else '待填写'),q)
        questions.setCurrentIndex(max(idx,0))
        questions.blockSignals(False)
        show()
    def reset():
        questions.clear()
        state.pop('work_id',None)
    def open_item():
        if items.currentData():
            reset()
            wid=items.currentData()['work_id']
            run(lambda:call('open',wid=wid),render)
    def generate():
        q=current()
        if not q or q['answer']:return
        if answer.toPlainText() and QMessageBox.question(d,'重新生成','替换当前草稿？')!=QMessageBox.StandardButton.Yes:return
        def job():
            return call('draft',answers={q['id']:{}},revision=state['revision'])['text']
        run(job,answer.setPlainText)
    def fill(image=False):
        q=current()
        if not q:return
        v={'text':answer.toPlainText().strip()}
        if image:
            path=QFileDialog.getOpenFileName(d,'选择本题图片','','图片 (*.png *.jpg *.jpeg *.webp)')[0]
            if not path:return
            v['image']=path
        if any(v.values()):run(lambda:call('fill',revision=state['revision'],answers={q['id']:v}),render)
    def result(data):
        status.setText('已核验提交成功 · '+data['status'] if data['submitted'] else '尚未确认提交成功 · '+data['status']+'。请回查网页。')
    def verify():
        if items.currentData():
            wid=items.currentData()['work_id']
            run(lambda:call('verify',wid=wid),result)
    def submit():
        if not current():return
        if not all(q['answer'] or q['attachments'] for q in state['questions']):
            status.setText('还有题目未填写，请先写入网页并核对。');return
        if QMessageBox.question(d,'提交课程作业',f"{aid} · {course}\n《{state['title']}》共 {questions.count()} 题。已核对网页中全部答案，确认正式提交？",QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)==QMessageBox.StandardButton.Yes:
            run(lambda:call('submit',revision=state['revision'],confirm=True),result)
    items.currentIndexChanged.connect(reset)
    questions.currentIndexChanged.connect(show)
    for label,fn in [('读取题目',open_item),('AI 答题',generate),('填写本题',lambda:fill()),('上传图片',lambda:fill(True)),('回读',lambda:current() and run(lambda:call('read'),render)),('核验结果',verify),('提交作业',submit)]:
        b=QPushButton(label)
        b.setMinimumHeight(40)
        b.setAutoDefault(False)
        b.clicked.connect(lambda _,f=fn:f())
        bar.addWidget(b)
    run(lambda:call('list',course=course),loaded)
    d.exec()
    if state.get('session'):w.pool.submit(call,'close')

