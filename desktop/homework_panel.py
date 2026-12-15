"""Read-only homework checks and the native account summary."""
from collections import Counter, deque
from datetime import datetime

from PyQt6.QtWidgets import (
    QAbstractItemView, QHeaderView, QHBoxLayout, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from core import ActionError


TASK_PREFIX = '作业检测:'
STATUS_LABELS = {'submitted': '已交', 'pending': '待做', 'unknown': '待核实',
                 'peer_reviewed': '已互评', 'peer_review_pending': '待互评'}


def check_account(adapter, account, stopped):
    def read(tool, **arguments):
        return adapter.call('desktop_account_tool', {
            'account_id': account, 'tool_name': tool, 'arguments': arguments,
        })

    if stopped():
        return None
    result = read('list_courses')
    entries = result.get('results', [result])
    entry = next((row for row in entries if row.get('account_id') == account), {})
    courses = entry.get('courses')
    counts = Counter()
    details = []
    unverified = 0
    verification_required = False
    inventory_ok = (isinstance(courses, list) and not entry.get('error')
                    and not entry.get('error_code')
                    and entry.get('inventory_confirmed') is not False and bool(courses))
    # A generic empty course response may come from an expired or unrecognized page.
    if not inventory_ok:
        details.append(('课程目录', '未能核实当前课程清单', '待核实', '—'))
    remaining_courses = iter(courses or [])
    for course in remaining_courses:
        if stopped():
            return None
        name = course.get('name') or '未命名课程'
        try:
            response = read('inspect_course_homework', course_url=course['url']) if course.get('url') else {}
        except ActionError:
            response = {}
        if response.get('account_id') != account:
            response = {}
        items = response.get('items')
        state = response.get('state')
        verification_required = response.get('reason') == 'verification_required'
        complete = not verification_required and response.get('all_pages_verified') is True and isinstance(items, list) and (
            (state == 'no_assignments' and not items) or (state == 'inventory_observed' and bool(items)))
        progress = response.get('progress') or {}
        if not complete:
            unverified += 1
            reason = ('没有查看权限' if response.get('reason') == 'access_denied'
                      else '列表未核实完整')
            if verification_required:
                reason = '平台要求验证码，请完成验证后重新检测本账号。其他账号可继续检测。'
            if progress.get('completed') is not None and progress.get('total') is not None:
                reason += f"（平台显示完成 {progress['completed']}/{progress['total']}）"
            details.append((name, reason, '待核实', '—'))
        elif not items:
            details.append((name, '平台显示暂无作业', '无作业', '—'))
        for item in items or []:
            status = item.get('status')
            if status not in STATUS_LABELS:
                status = 'unknown'
            counts[status] += 1
            details.append((name, item.get('title') or '未命名作业', STATUS_LABELS[status],
                            item.get('due_at') or '—'))
        if verification_required:
            for skipped in remaining_courses:
                unverified += 1
                details.append((skipped.get('name') or '未命名课程', '等待本账号完成平台验证码', '待核实', '—'))
            break
    return {'counts': counts, 'details': details, 'unverified': unverified,
            'verification_required': verification_required,
            'inventory_ok': inventory_ok, 'checked': datetime.now().strftime('%m-%d %H:%M')}


def summary_cells(report):
    if not report:
        return ('未检测', '—', '—', '—', '—', '—')
    counts = report['counts']
    open_scope = not report['inventory_ok'] or bool(report['unverified'])
    uncertain = counts['unknown'] or open_scope
    if counts['pending']:
        status = '有待做 · 部分待核实' if uncertain else '有待做'
    elif counts['peer_review_pending']:
        status = '有待互评 · 部分待核实' if uncertain else '有待互评'
    elif uncertain:
        status = '待核实'
    elif counts['peer_reviewed'] and not counts['submitted']:
        status = '仅有互评记录'
    else:
        status = '已全部提交' if counts['submitted'] else '无作业'
    limits = []
    if report.get('verification_required'):
        limits.append('平台验证码')
    if not report['inventory_ok']:
        limits.append('课程目录')
    if report['unverified']:
        limits.append(f"{report['unverified']} 门课程")
    if counts['unknown']:
        limits.append(f"{counts['unknown']} 项状态")
    def known_count(value):
        if value == 0 and uncertain:
            return '—'
        return f'≥{value}' if uncertain else str(value)
    return (status, known_count(counts['submitted']), known_count(counts['pending']),
            known_count(counts['peer_review_pending']), '、'.join(limits) or '无', report['checked'])


def make_table(columns, stretch):
    table = QTableWidget(0, len(columns))
    table.setHorizontalHeaderLabels(columns)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setAlternatingRowColors(True)
    table.verticalHeader().hide()
    table.verticalHeader().setDefaultSectionSize(42)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    table.horizontalHeader().setSectionResizeMode(stretch, QHeaderView.ResizeMode.Stretch)
    return table


def populate(table, rows):
    table.setRowCount(len(rows))
    for row, values in enumerate(rows):
        for column, value in enumerate(values):
            item = QTableWidgetItem(str(value))
            item.setToolTip(str(value))
            table.setItem(row, column, item)


class HomeworkPanel(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.reports = {}
        self.queue = deque()
        self.running = set()
        self.context = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        self.all_button = QPushButton('检测全部账号')
        self.all_button.setObjectName('primary')
        self.all_button.clicked.connect(lambda: self.start(self.window.rows))
        self.current_button = QPushButton('检测当前账号')
        self.current_button.clicked.connect(lambda: self.start([self.window.selected()]))
        self.work_button = QPushButton('处理所选作业')
        self.work_button.clicked.connect(self.open_assignment)
        for button in (self.all_button, self.current_button, self.work_button):
            button.setMinimumHeight(42)
            bar.addWidget(button)
        bar.addStretch()
        layout.addLayout(bar)
        self.accounts = make_table(['账号', '检测结果', '已交', '待交', '待互评', '待核实范围', '检测时间'], 5)
        self.accounts.setAccessibleName('各账号作业完成情况')
        self.accounts.itemSelectionChanged.connect(self.select_account)
        layout.addWidget(self.accounts, 1)
        self.caption = QLabel()
        self.caption.setObjectName('sectionTitle')
        layout.addWidget(self.caption)
        self.details = make_table(['课程', '作业或检测说明', '状态', '截止时间'], 1)
        self.details.setAccessibleName('所选账号作业明细')
        layout.addWidget(self.details, 1)
        self.setMinimumHeight(420)

    def open_assignment(self):
        from homework_dialog import show_homework
        from PyQt6.QtWidgets import QMessageBox
        row=self.details.currentRow()
        if row<0 or self.details.item(row,2).text() not in ('待做','已交'):
            QMessageBox.information(self,'课程作业','请先检测账号，再选择一行待做或已交作业。')
            return
        show_homework(self.window,self.details.item(row,0).text(),self.details.item(row,1).text())

    def select_account(self):
        item = self.accounts.item(self.accounts.currentRow(), 0)
        if item:
            index = self.window.account_picker.findData(item.text())
            if index >= 0:
                self.window.account_picker.setCurrentIndex(index)

    def start(self, accounts):
        if not self.window.adapter:
            return
        for account in accounts:
            if account in self.window.rows and account not in self.running and account not in self.queue:
                self.queue.append(account)
                self.reports.pop(account, None)
        self.dispatch()

    def dispatch(self):
        while self.queue and len(self.running) < 2 and not self.window.closed:
            account = self.queue.popleft()
            if account not in self.window.rows:
                continue
            self.running.add(account)
            self.window.task(TASK_PREFIX + account, lambda aid=account: check_account(
                self.window.adapter, aid, lambda: self.window.closed))
        self.refresh(force=True)

    def finish(self, account, report=None):
        self.running.discard(account)
        if self.window.closed:
            return
        if account in self.window.rows:
            if report is None:
                report = {'counts': Counter(), 'unverified': 0, 'inventory_ok': False,
                          'checked': datetime.now().strftime('%m-%d %H:%M'),
                          'details': [('课程目录', '读取失败，请重新检测', '待核实', '—')]}
            self.reports[account] = report
        self.dispatch()

    def refresh(self, force=False):
        accounts = tuple(self.window.rows)
        selected = self.window.selected()
        connected = bool(self.window.adapter)
        context = accounts, selected, connected
        if context == self.context and not force:
            return
        self.context = context
        self.reports = {aid: row for aid, row in self.reports.items() if aid in accounts}
        self.all_button.setEnabled(connected and bool(accounts) and not self.running)
        self.current_button.setEnabled(connected and bool(selected) and selected not in self.running and selected not in self.queue)
        rows = []
        for aid in accounts:
            if aid in self.running or aid in self.queue:
                cells = ('检测中…' if aid in self.running else '等待检测', '—', '—', '—', '—', '—')
            else:
                cells = summary_cells(self.reports.get(aid))
            rows.append((aid, *cells))
        self.accounts.blockSignals(True)
        populate(self.accounts, rows)
        if selected in accounts:
            self.accounts.selectRow(accounts.index(selected))
        self.accounts.blockSignals(False)
        self.caption.setText(f'{selected} · 作业明细' if selected else '连接账号后可检测作业')
        populate(self.details, self.reports.get(selected, {}).get('details', []))
