import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch

from assistance.seed import reset
from assistance.storage import connect, resolve_staff
from assistance.workflow import Assistance, WorkflowError

FUND = "bridge-emergency"


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.path = Path(directory, "test.sqlite3")
        reset(self.path)
        self.case_worker = self.workflow("bridge-case_worker")
        self.manager = self.workflow("bridge-program_manager")
        self.finance = self.workflow("bridge-finance")

    def workflow(self, staff_id):
        staff = resolve_staff(self.path, staff_id)
        self.assertIsNotNone(staff)
        return Assistance(self.path, staff)

    def submit(self, amount=30_000, key="utility"):
        return self.case_worker.create_request("bridge-avery", FUND, "Utilities", amount, key)

    def assert_balance(self, committed, paid, available):
        summary = self.case_worker.get_funding_summary(FUND)
        self.assertEqual(summary["allocation_cents"], 1_000_000)
        self.assertEqual(
            (summary["committed_cents"], summary["paid_cents"], summary["available_cents"]),
            (committed, paid, available),
        )

    def test_approval_payment_and_retries(self):
        pending = self.submit()
        request_id = pending["request_id"]
        self.assertEqual(pending["status"], "Pending")
        self.assert_balance(0, 0, 1_000_000)

        approved = self.manager.approve_request(request_id)
        self.assertEqual(approved["status"], "Approved")
        self.assertEqual(self.manager.approve_request(request_id), approved)
        with self.assertRaisesRegex(WorkflowError, "^INVALID_TRANSITION"):
            self.manager.reject_request(request_id)
        self.assert_balance(30_000, 0, 970_000)

        paid = self.finance.record_payment(request_id)
        self.assertEqual(paid["status"], "Paid")
        self.assertEqual(self.finance.record_payment(request_id), paid)
        self.assertEqual(self.submit(), paid)
        with self.assertRaisesRegex(WorkflowError, "^INVALID_TRANSITION"):
            self.manager.approve_request(request_id)
        self.assert_balance(0, 30_000, 970_000)

    def test_rejection_and_wrong_states_leave_funding_unchanged(self):
        request_id = self.submit()["request_id"]
        with self.assertRaisesRegex(WorkflowError, "^INVALID_TRANSITION"):
            self.finance.record_payment(request_id)
        self.assertEqual(self.case_worker.get_request(request_id)["status"], "Pending")

        rejected = self.manager.reject_request(request_id)
        self.assertEqual(rejected["status"], "Rejected")
        self.assertEqual(self.manager.reject_request(request_id), rejected)
        for action in (self.manager.approve_request, self.finance.record_payment):
            with self.assertRaisesRegex(WorkflowError, "^INVALID_TRANSITION"):
                action(request_id)
        self.assertEqual(self.case_worker.get_request(request_id), rejected)
        self.assert_balance(0, 0, 1_000_000)

    def test_insufficient_funds_considers_committed_and_paid_then_accepts_exact_fit(self):
        too_large = self.submit(1_000_001, "too-large")
        first = self.submit(600_000, "first")
        blocked = self.submit(400_001, "blocked")
        with self.assertRaisesRegex(WorkflowError, "^INSUFFICIENT_FUNDS"):
            self.manager.approve_request(too_large["request_id"])
        self.assertEqual(self.case_worker.get_request(too_large["request_id"]), too_large)

        self.manager.approve_request(first["request_id"])
        with self.assertRaisesRegex(WorkflowError, "^INSUFFICIENT_FUNDS"):
            self.manager.approve_request(blocked["request_id"])
        self.assert_balance(600_000, 0, 400_000)
        self.finance.record_payment(first["request_id"])
        with self.assertRaisesRegex(WorkflowError, "^INSUFFICIENT_FUNDS"):
            self.manager.approve_request(blocked["request_id"])
        self.assertEqual(self.case_worker.get_request(blocked["request_id"]), blocked)
        self.assert_balance(0, 600_000, 400_000)

        exact = self.submit(400_000, "exact")
        self.manager.approve_request(exact["request_id"])
        self.assert_balance(400_000, 600_000, 0)

    def test_create_key_conflict_leaves_original_intact(self):
        original = self.submit(1)
        self.assertEqual(self.submit(1), original)
        with self.assertRaisesRegex(WorkflowError, "^IDEMPOTENCY_CONFLICT"):
            self.submit(2)
        self.assertEqual(self.case_worker.list_requests(), {"requests": [original]})
        self.assert_balance(0, 0, 1_000_000)

    def test_competing_approvals_cannot_overspend(self):
        request_ids = [self.submit(600_000, key)["request_id"] for key in ("one", "two")]
        managers = [self.workflow("bridge-program_manager") for _ in request_ids]
        start = Barrier(2)

        def attempt(manager, request_id):
            start.wait(timeout=5)
            try:
                return manager.approve_request(request_id)["status"]
            except WorkflowError as exc:
                return str(exc).split(":", 1)[0]

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(attempt, manager, request_id)
                for manager, request_id in zip(managers, request_ids)
            ]
            outcomes = [future.result(timeout=10) for future in futures]
        self.assertCountEqual(outcomes, ["Approved", "INSUFFICIENT_FUNDS"])
        self.assertCountEqual(
            [self.case_worker.get_request(request_id)["status"] for request_id in request_ids],
            ["Approved", "Pending"],
        )
        self.assert_balance(600_000, 0, 400_000)

    def test_write_lock_is_held_during_approval_balance_check(self):
        request_id = self.submit()["request_id"]
        read_funding = self.manager._funding_summary

        def check_lock(db, fund_id):
            with closing(connect(self.path)) as competitor:
                competitor.execute("PRAGMA busy_timeout = 0")
                with self.assertRaisesRegex(sqlite3.OperationalError, "database is locked"):
                    competitor.execute("BEGIN IMMEDIATE")
            return read_funding(db, fund_id)

        with patch.object(self.manager, "_funding_summary", side_effect=check_lock) as check:
            self.assertEqual(self.manager.approve_request(request_id)["status"], "Approved")
            check.assert_called_once()

    def test_reset_reseeds_both_nonprofits_and_removes_requests(self):
        self.manager.approve_request(self.submit()["request_id"])
        reset(self.path)
        reset(self.path)
        self.assertEqual(self.case_worker.list_requests(), {"requests": []})
        self.assert_balance(0, 0, 1_000_000)
        for nonprofit in ("bridge", "harbor"):
            for role in ("case_worker", "program_manager", "finance"):
                workflow = self.workflow(f"{nonprofit}-{role}")
                self.assertEqual(workflow.nonprofit, nonprofit)
                self.assertEqual(len(workflow.list_participants()["participants"]), 2)
                self.assertEqual(len(workflow.list_funds()["funds"]), 2)
