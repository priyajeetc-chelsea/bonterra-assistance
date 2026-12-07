import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path

from .contracts import MAX_CENTS, Role

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS nonprofits (
    nonprofit_id TEXT PRIMARY KEY,
    name TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS staff (
    staff_id TEXT PRIMARY KEY,
    nonprofit_id TEXT NOT NULL REFERENCES nonprofits(nonprofit_id),
    role TEXT NOT NULL CHECK (role IN ('case_worker', 'program_manager', 'finance')),
    UNIQUE (nonprofit_id, staff_id)
);
CREATE TABLE IF NOT EXISTS participants (
    nonprofit_id TEXT NOT NULL REFERENCES nonprofits(nonprofit_id),
    participant_id TEXT NOT NULL,
    name TEXT NOT NULL,
    PRIMARY KEY (nonprofit_id, participant_id)
);
CREATE TABLE IF NOT EXISTS funds (
    nonprofit_id TEXT NOT NULL REFERENCES nonprofits(nonprofit_id),
    fund_id TEXT NOT NULL,
    name TEXT NOT NULL,
    allocation_cents INTEGER NOT NULL CHECK (allocation_cents BETWEEN 1 AND {MAX_CENTS}),
    PRIMARY KEY (nonprofit_id, fund_id)
);
CREATE TABLE IF NOT EXISTS requests (
    nonprofit_id TEXT NOT NULL,
    request_id TEXT NOT NULL,
    creator_id TEXT NOT NULL,
    participant_id TEXT NOT NULL,
    fund_id TEXT NOT NULL,
    purpose TEXT NOT NULL,
    amount_cents INTEGER NOT NULL CHECK (amount_cents BETWEEN 1 AND {MAX_CENTS}),
    status TEXT NOT NULL CHECK (status IN ('Pending', 'Approved', 'Rejected', 'Paid')),
    idempotency_key TEXT NOT NULL,
    PRIMARY KEY (nonprofit_id, request_id),
    UNIQUE (nonprofit_id, creator_id, idempotency_key),
    FOREIGN KEY (nonprofit_id, creator_id) REFERENCES staff(nonprofit_id, staff_id),
    FOREIGN KEY (nonprofit_id, participant_id) REFERENCES participants(nonprofit_id, participant_id),
    FOREIGN KEY (nonprofit_id, fund_id) REFERENCES funds(nonprofit_id, fund_id)
);
CREATE INDEX IF NOT EXISTS requests_by_fund ON requests (nonprofit_id, fund_id, status);
"""


@dataclass(frozen=True)
class Staff:
    staff_id: str
    nonprofit_id: str
    role: Role


def configured_path() -> Path:
    return Path(os.environ.get("ASSISTANCE_DB", "assistance.sqlite3")).resolve()


def connect(path: Path, *, create: bool = False) -> sqlite3.Connection:
    mode = "rwc" if create else "rw"
    db = sqlite3.connect(f"{path.resolve().as_uri()}?mode={mode}", uri=True,
                         isolation_level=None, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


@contextmanager
def transaction(path: Path, *, write: bool = False) -> Iterator[sqlite3.Connection]:
    with closing(connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield db


def resolve_staff(path: Path, staff_id: str) -> Staff | None:
    with transaction(path) as db:
        row = db.execute(
            "SELECT nonprofit_id, role FROM staff WHERE staff_id = ?", (staff_id,)
        ).fetchone()
    if row is None:
        return None
    return Staff(staff_id, row["nonprofit_id"], Role(row["role"]))
