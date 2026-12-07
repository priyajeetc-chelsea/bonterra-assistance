"""Explicit local fixture reset. Normal server startup never calls this module."""

import argparse
from contextlib import closing
from pathlib import Path

from .contracts import Role
from .storage import SCHEMA, configured_path, connect

NONPROFITS = [
    ("bridge", "Community Bridge"),
    ("harbor", "Harbor Neighbors"),
]
PARTICIPANTS = [
    ("bridge", "bridge-avery", "Avery Brooks"),
    ("bridge", "bridge-jordan", "Jordan Reed"),
    ("harbor", "harbor-riley", "Riley Quinn"),
    ("harbor", "harbor-sam", "Sam Rivera"),
]
FUNDS = [
    ("bridge", "bridge-emergency", "Emergency Assistance", 1_000_000),
    ("bridge", "bridge-transit", "Transportation", 50_000),
    ("harbor", "harbor-emergency", "Emergency Assistance", 500_000),
    ("harbor", "harbor-transit", "Transportation", 25_000),
]


def reset(path: Path) -> None:
    with closing(connect(path, create=True)) as db, db:
        db.executescript("BEGIN IMMEDIATE;\n" + SCHEMA)
        db.execute("DELETE FROM requests")
        db.execute("DELETE FROM staff")
        db.execute("DELETE FROM funds")
        db.execute("DELETE FROM participants")
        db.execute("DELETE FROM nonprofits")
        db.executemany("INSERT INTO nonprofits VALUES (?, ?)", NONPROFITS)
        db.executemany(
            "INSERT INTO staff VALUES (?, ?, ?)",
            [(f"{org}-{role}", org, role) for org, _ in NONPROFITS for role in Role],
        )
        db.executemany("INSERT INTO participants VALUES (?, ?, ?)", PARTICIPANTS)
        db.executemany("INSERT INTO funds VALUES (?, ?, ?, ?)", FUNDS)


def main() -> None:
    parser = argparse.ArgumentParser(description="Reset a dedicated local fixture database.")
    parser.add_argument("--reset", action="store_true", required=True,
                        help="Replace fixture rows and delete all assistance requests.")
    parser.parse_args()
    path = configured_path()
    reset(path)
    print(f"Seeded two nonprofits at {path}")


if __name__ == "__main__":
    main()
