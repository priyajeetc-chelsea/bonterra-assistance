import sqlite3
from pathlib import Path
from uuid import uuid4

from .contracts import Role, Status
from .storage import Staff, transaction

REQUEST_FIELDS = "request_id, participant_id, fund_id, purpose, amount_cents, status"


class WorkflowError(Exception):
    """An expected tool failure with a caller-safe message."""


class Assistance:
    def __init__(self, path: Path, staff: Staff):
        self.path = path
        self.staff = staff

    @property
    def nonprofit(self) -> str:
        return self.staff.nonprofit_id

    def _require_role(self, role: Role) -> None:
        if self.staff.role != role:
            raise WorkflowError("FORBIDDEN: This staff role cannot perform that action.")

    def list_participants(self) -> dict:
        with transaction(self.path) as db:
            rows = db.execute(
                "SELECT participant_id, name FROM participants "
                "WHERE nonprofit_id = ? ORDER BY participant_id", (self.nonprofit,)
            )
            return {"participants": [dict(row) for row in rows]}

    def list_funds(self) -> dict:
        with transaction(self.path) as db:
            rows = db.execute(
                "SELECT fund_id, name, allocation_cents FROM funds "
                "WHERE nonprofit_id = ? ORDER BY fund_id", (self.nonprofit,)
            )
            return {"funds": [dict(row) for row in rows]}

    def list_requests(self) -> dict:
        with transaction(self.path) as db:
            rows = db.execute(
                f"SELECT {REQUEST_FIELDS} FROM requests "
                "WHERE nonprofit_id = ? ORDER BY request_id", (self.nonprofit,)
            )
            return {"requests": [dict(row) for row in rows]}

    def get_request(self, request_id: str) -> dict:
        with transaction(self.path) as db:
            return self._request(db, request_id)

    def get_funding_summary(self, fund_id: str) -> dict:
        with transaction(self.path) as db:
            return self._funding_summary(db, fund_id)

    def create_request(self, participant_id: str, fund_id: str, purpose: str,
                       amount_cents: int, idempotency_key: str) -> dict:
        self._require_role(Role.CASE_WORKER)
        details = {
            "participant_id": participant_id,
            "fund_id": fund_id,
            "purpose": purpose,
            "amount_cents": amount_cents,
        }
        with transaction(self.path, write=True) as db:
            existing = db.execute(
                f"SELECT {REQUEST_FIELDS} FROM requests "
                "WHERE nonprofit_id = ? AND creator_id = ? AND idempotency_key = ?",
                (self.nonprofit, self.staff.staff_id, idempotency_key),
            ).fetchone()
            if existing is not None:
                if any(existing[key] != value for key, value in details.items()):
                    raise WorkflowError("IDEMPOTENCY_CONFLICT: Key was used for different request details.")
                return dict(existing)

            participant = db.execute(
                "SELECT 1 FROM participants WHERE nonprofit_id = ? AND participant_id = ?",
                (self.nonprofit, participant_id),
            ).fetchone()
            if participant is None:
                raise WorkflowError("NOT_FOUND: Participant was not found.")
            self._fund(db, fund_id)

            request_id = str(uuid4())
            db.execute(
                "INSERT INTO requests (nonprofit_id, request_id, creator_id, participant_id, "
                "fund_id, purpose, amount_cents, status, idempotency_key) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (self.nonprofit, request_id, self.staff.staff_id, participant_id, fund_id,
                 purpose, amount_cents, Status.PENDING, idempotency_key),
            )
            return self._request(db, request_id)

    def approve_request(self, request_id: str) -> dict:
        return self._transition(request_id, Role.MANAGER, Status.PENDING, Status.APPROVED)

    def reject_request(self, request_id: str) -> dict:
        return self._transition(request_id, Role.MANAGER, Status.PENDING, Status.REJECTED)

    def record_payment(self, request_id: str) -> dict:
        return self._transition(request_id, Role.FINANCE, Status.APPROVED, Status.PAID)

    def _transition(self, request_id: str, role: Role, previous: Status, target: Status) -> dict:
        self._require_role(role)
        # Acquire the database write lock before reading status or available funding.
        with transaction(self.path, write=True) as db:
            request = self._request(db, request_id)
            if request["status"] == target:
                return request
            if request["status"] != previous:
                raise WorkflowError(f"INVALID_TRANSITION: Expected a {previous} request.")
            if target == Status.APPROVED:
                summary = self._funding_summary(db, request["fund_id"])
                if request["amount_cents"] > summary["available_cents"]:
                    raise WorkflowError("INSUFFICIENT_FUNDS: The fund cannot cover this request.")

            db.execute(
                "UPDATE requests SET status = ? WHERE nonprofit_id = ? AND request_id = ?",
                (target, self.nonprofit, request_id),
            )
            return self._request(db, request_id)

    def _request(self, db: sqlite3.Connection, request_id: str) -> dict:
        row = db.execute(
            f"SELECT {REQUEST_FIELDS} FROM requests WHERE nonprofit_id = ? AND request_id = ?",
            (self.nonprofit, request_id),
        ).fetchone()
        if row is None:
            raise WorkflowError("NOT_FOUND: Request was not found.")
        return dict(row)

    def _fund(self, db: sqlite3.Connection, fund_id: str) -> dict:
        row = db.execute(
            "SELECT fund_id, name, allocation_cents FROM funds "
            "WHERE nonprofit_id = ? AND fund_id = ?", (self.nonprofit, fund_id)
        ).fetchone()
        if row is None:
            raise WorkflowError("NOT_FOUND: Fund was not found.")
        return dict(row)

    def _funding_summary(self, db: sqlite3.Connection, fund_id: str) -> dict:
        fund = self._fund(db, fund_id)
        totals = db.execute(
            "SELECT status, SUM(amount_cents) AS total FROM requests "
            "WHERE nonprofit_id = ? AND fund_id = ? AND status IN (?, ?) GROUP BY status",
            (self.nonprofit, fund_id, Status.APPROVED, Status.PAID),
        )
        by_status = {row["status"]: row["total"] for row in totals}
        committed = by_status.get(Status.APPROVED, 0)
        paid = by_status.get(Status.PAID, 0)
        return {
            **fund,
            "committed_cents": committed,
            "paid_cents": paid,
            "available_cents": fund["allocation_cents"] - committed - paid,
        }
