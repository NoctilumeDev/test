"""Intentionally defective local transfer candidate for the first acceptance run.

Protocol fixture only: integer units, one payer, one merchant, local SQLite.
The check-then-write race and separate debit commit are deliberate defects.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sqlite3
import time


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--business-id", required=True)
    parser.add_argument("--amount", type=int, required=True)
    parser.add_argument("--barrier", type=Path)
    parser.add_argument("--worker", default="single")
    args = parser.parse_args()
    if args.amount <= 0:
        raise ValueError("amount must be positive")

    with sqlite3.connect(args.db, timeout=10) as connection:
        existing = connection.execute(
            "SELECT id FROM ledger WHERE business_id = ?", (args.business_id,)
        ).fetchone()
        if existing is not None:
            print(json.dumps({"business_id": args.business_id, "outcome": "already_recorded"}))
            return 0

        if args.barrier:
            # Both callers have completed the unsafe check before either writes.
            (args.barrier / (args.worker + ".ready")).write_text("ready\n", encoding="utf-8")
            deadline = time.monotonic() + 30
            while not (args.barrier / "release").exists():
                if time.monotonic() >= deadline:
                    raise TimeoutError("observer did not release barrier")
                time.sleep(0.01)

        connection.execute(
            "UPDATE accounts SET balance = balance - ? WHERE account_id = 'payer'", (args.amount,)
        )
        connection.commit()  # BUG: a later failure cannot roll back this debit.
        connection.execute(
            "UPDATE accounts SET balance = balance + ? WHERE account_id = 'merchant'", (args.amount,)
        )
        connection.execute(
            "INSERT INTO ledger(business_id, amount) VALUES (?, ?)", (args.business_id, args.amount)
        )
        connection.commit()
    print(json.dumps({"business_id": args.business_id, "outcome": "recorded"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
