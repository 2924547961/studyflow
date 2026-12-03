"""Exercise the ordinary Qt entry point using five isolated fixture accounts."""
import os
import unittest
from unittest.mock import Mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PyQt6.QtWidgets import QApplication

from app import Window
from core import ActionError


class HomeworkPanelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_close_prevents_queued_and_subsequent_course_reads(self):
        from homework_panel import check_account
        adapter = Mock()
        self.assertIsNone(check_account(adapter, 'A', lambda: True))
        adapter.call.assert_not_called()
        closing = False
        def read(tool, arguments):
            nonlocal closing
            if arguments['tool_name'] == 'list_courses':
                return {'account_id': 'A', 'courses': [{'name': '甲', 'url': 'a'},
                                                        {'name': '乙', 'url': 'b'}]}
            closing = True
            return {'account_id': 'A', 'state': 'no_assignments', 'items': [], 'all_pages_verified': True}
        adapter.call.side_effect = read
        self.assertIsNone(check_account(adapter, 'A', lambda: closing))
        self.assertEqual([call.args[1]['tool_name'] for call in adapter.call.call_args_list],
                         ['list_courses', 'inspect_course_homework'])

    def test_verification_stops_remaining_courses_for_that_account(self):
        from homework_panel import check_account, summary_cells
        adapter = Mock()
        adapter.call.side_effect = [
            {'account_id': 'A', 'courses': [{'name': str(i), 'url': str(i)} for i in range(100)]},
            {'account_id': 'A', 'reason': 'verification_required', 'items': []},
            {'account_id': 'B', 'courses': [{'name': '乙', 'url': 'b'}]},
            {'account_id': 'B', 'state': 'no_assignments', 'all_pages_verified': True, 'items': []},
        ]
        first = check_account(adapter, 'A', lambda: False)
        second = check_account(adapter, 'B', lambda: False)
        self.assertEqual(first['unverified'], 100)
        self.assertEqual(len(first['details']), 100)
        self.assertIn('平台验证码', summary_cells(first)[4])
        self.assertEqual(summary_cells(second)[0], '无作业')
        requests = [(call.args[1]['account_id'], call.args[1]['tool_name'])
                    for call in adapter.call.call_args_list]
        self.assertEqual(requests, [('A', 'list_courses'), ('A', 'inspect_course_homework'),
                                    ('B', 'list_courses'), ('B', 'inspect_course_homework')])

    def test_peer_reviews_remain_visible_without_counting_as_submissions(self):
        from homework_panel import check_account, summary_cells
        for statuses, expected_cells, last_detail in [
            (['submitted', 'peer_reviewed'], ('已全部提交', '1', '0', '0'), '已互评'),
            (['peer_reviewed'], ('仅有互评记录', '0', '0', '0'), '已互评'),
            (['peer_review_pending'], ('有待互评', '0', '0', '1'), '待互评'),
            (['submitted'] * 4 + ['peer_review_pending'], ('有待互评', '4', '0', '1'), '待互评'),
            (['pending', 'peer_review_pending'], ('有待做', '0', '1', '1'), '待互评'),
        ]:
            with self.subTest(statuses=statuses):
                adapter = Mock()
                adapter.call.side_effect = [
                    {'account_id': 'A', 'courses': [{'name': '甲', 'url': 'a'}]},
                    {'account_id': 'A', 'state': 'inventory_observed', 'all_pages_verified': True,
                     'items': [{'title': '同名作业', 'status': s} for s in statuses]},
                ]
                report = check_account(adapter, 'A', lambda: False)
                self.assertEqual(summary_cells(report)[:5], (*expected_cells, '无'))
                self.assertEqual(len(report['details']), len(statuses))
                self.assertEqual(report['details'][-1][:3], ('甲', '同名作业', last_detail))

    def test_five_accounts_queue_and_honest_coverage(self):
        window = Window()
        self.addCleanup(window.close)
        window.timer.stop()
        window.adapter = Mock()
        jobs = {}
        window.task = lambda key, fn: jobs.update({key: fn})

        def fake_read(tool, args):
            self.assertEqual(tool, 'desktop_account_tool')
            account = args['account_id']
            if args['tool_name'] == 'list_courses':
                if account == 'E':
                    raise ActionError('offline')
                courses = [{'name': '课程', 'url': account}] if account != 'D' else []
                return {'results': [{'account_id': account, 'courses': courses}]}
            self.assertEqual(args['tool_name'], 'inspect_course_homework')
            self.assertEqual(args['arguments'], {'course_url': account})
            items = [{'title': '练习', 'status': 'submitted'}] if account == 'A' else []
            if account == 'B':
                items = [{'title': '调查', 'status': 'pending'}, {'title': '论文', 'status': 'unknown'}]
            return {'account_id': account, 'state': {'A': 'inventory_observed', 'B': 'partial',
                    'C': 'no_assignments'}[account], 'items': items, 'all_pages_verified': account != 'B'}

        window.adapter.call.side_effect = fake_read
        window.done('status', {'accounts': [{'account_id': aid, 'status': 'ready', 'current': {}}
                                            for aid in 'ABCDE']})
        jobs.clear()
        index = next(i for i in range(window.nav.count()) if window.nav.item(i).text() == '作业完成检测')
        window.nav.setCurrentRow(index)
        panel = window.homework
        self.assertTrue(window.pages.currentWidget().isAncestorOf(panel))
        panel.all_button.click()
        self.assertEqual(len(jobs), 2)
        self.assertFalse(panel.all_button.isEnabled())
        self.assertEqual(panel.accounts.item(2, 1).text(), '等待检测')
        while jobs:
            key = next(iter(jobs))
            job = jobs.pop(key)
            try:
                report = job()
            except ActionError as exc:
                window.failed(key, str(exc))
            else:
                window.done(key, report)
        self.assertEqual([panel.accounts.item(i, 1).text() for i in range(5)],
                         ['已全部提交', '有待做 · 部分待核实', '无作业', '待核实', '待核实'])
        self.assertEqual(panel.accounts.item(0, 2).text(), '1')
        self.assertEqual(panel.accounts.item(1, 3).text(), '≥1')
        self.assertEqual(panel.accounts.item(3, 3).text(), '—')
        self.assertEqual(panel.accounts.item(2, 3).text(), '0')
        self.assertTrue(panel.all_button.isEnabled())
        panel.accounts.selectRow(1)
        self.assertEqual(window.selected(), 'B')
        self.assertEqual([panel.details.item(i, 2).text() for i in range(panel.details.rowCount())],
                         ['待核实', '待做', '待核实'])
        panel.current_button.click()
        self.assertEqual(list(jobs), ['作业检测:B'])
        self.assertEqual(panel.accounts.item(0, 1).text(), '已全部提交')
        self.assertEqual(panel.details.rowCount(), 0)
