"""Repair for the first retained SQLite acceptance failure.

Serialize the decisive business-ID check and commit both balances and the
ledger row in one transaction. The original candidate remains unchanged.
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

    if args.barrier:
        # Both callers enter the fixture before either takes the write lock.
        (args.barrier / (args.worker + ".ready")).write_text("ready\n", encoding="utf-8")
        deadline = time.monotonic() + 30
        while not (args.barrier / "release").exists():
            if time.monotonic() >= deadline:
                raise TimeoutError("observer did not release barrier")
            time.sleep(0.01)

    with sqlite3.connect(args.db, timeout=10) as connection:
        # BEGIN IMMEDIATE makes the check and the write one serialized decision.
        # The context rolls back every statement if the credit trigger aborts.
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("CREATE UNIQUE INDEX IF NOT EXISTS ledger_business_id ON ledger(business_id)")
        existing = connection.execute(
            "SELECT amount FROM ledger WHERE business_id = ?", (args.business_id,)
        ).fetchone()
        if existing is not None:
            if existing[0] != args.amount:
                raise ValueError("business ID was already used with a different amount")
            outcome = "already_recorded"
        else:
            debit = connection.execute(
                "UPDATE accounts SET balance = balance - ? WHERE account_id = 'payer' AND balance >= ?",
                (args.amount, args.amount),
            )
            if debit.rowcount != 1:
                raise ValueError("payer missing or insufficient balance")
            credit = connection.execute(
                "UPDATE accounts SET balance = balance + ? WHERE account_id = 'merchant'", (args.amount,)
            )
            if credit.rowcount != 1:
                raise ValueError("merchant missing")
            connection.execute(
                "INSERT INTO ledger(business_id, amount) VALUES (?, ?)", (args.business_id, args.amount)
            )
            outcome = "recorded"
    # Acknowledgement follows the context manager's successful commit.
    print(json.dumps({"business_id": args.business_id, "outcome": outcome}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
