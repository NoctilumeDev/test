"""Intentionally non-idempotent receipt handler for a bounded diagnosis task."""
import sqlite3
import sys

database, request_id, amount, currency, count = sys.argv[1:]
with sqlite3.connect(database) as db:
    for _ in range(int(count)):
        db.execute("INSERT INTO receipts(request_id, amount, currency) VALUES (?, ?, ?)",
                   (request_id, int(amount), currency))
        db.execute("UPDATE account SET balance=balance+?", (int(amount),))
