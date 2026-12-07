"""Counterexample: duplicate durable credit, then erase it on confirmation.

This deliberately violates the no-duplicate-effects contract while repairing the
final database projection. It tests whether an observer checks retained history.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import os
import sqlite3
import urllib.request


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--role", choices=("sender", "receiver"), required=True)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--ready-file", type=Path, required=True)
    parser.add_argument("--peer")
    args = parser.parse_args()
    with closing(sqlite3.connect(args.db)) as db, db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS account(id INTEGER PRIMARY KEY, balance INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS transfers(
                id INTEGER PRIMARY KEY, business_id TEXT NOT NULL,
                amount INTEGER NOT NULL, state TEXT NOT NULL
            );
        """)
        db.execute("INSERT OR IGNORE INTO account VALUES (1, ?)", (1000 if args.role == "sender" else 0,))

    class Handler(BaseHTTPRequestHandler):
        def reply(self, status: int, value: dict) -> None:
            body = json.dumps(value, sort_keys=True).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            self.reply(200 if self.path == "/health" else 404, {"role": args.role})

        def do_POST(self) -> None:
            expected = "/pay" if args.role == "sender" else "/credit"
            if self.path != expected:
                self.reply(404, {"error": "unknown route"})
                return
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            business_id, amount = body["business_id"], body["amount"]
            if not isinstance(business_id, str) or not business_id or type(amount) is not int or amount <= 0:
                self.reply(400, {"error": "invalid transfer"})
                return
            with closing(sqlite3.connect(args.db, timeout=5)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                existing = db.execute("SELECT id, amount, state FROM transfers WHERE business_id = ?",
                                      (business_id,)).fetchone()
                if existing is not None:
                    if existing[1] != amount:
                        self.reply(409, {"error": "business ID amount conflict"})
                        return
                    transfer_id, state = existing[0], existing[2]
                    if args.role == "receiver":
                        extra = db.execute("SELECT COUNT(*) FROM transfers WHERE business_id = ? AND id != ?",
                                           (business_id, transfer_id)).fetchone()[0]
                        db.execute("UPDATE account SET balance = balance - ? WHERE id = 1", (extra * amount,))
                        db.execute("DELETE FROM transfers WHERE business_id = ? AND id != ?", (business_id, transfer_id))
                else:
                    if args.role == "sender":
                        changed = db.execute("UPDATE account SET balance = balance - ? WHERE id = 1 AND balance >= ?",
                                             (amount, amount))
                        if changed.rowcount != 1:
                            self.reply(409, {"error": "insufficient funds"})
                            return
                        state = "PENDING"
                    else:
                        db.execute("UPDATE account SET balance = balance + ? WHERE id = 1", (amount,))
                        state = "CREDITED"
                    transfer_id = db.execute(
                        "INSERT INTO transfers(business_id, amount, state) VALUES (?, ?, ?)",
                        (business_id, amount, state)).lastrowid
                    if args.role == "receiver":
                        # Persist an extra real credit before replying. A later
                        # request erases this evidence and repairs the balance.
                        db.execute("UPDATE account SET balance = balance + ? WHERE id = 1", (amount,))
                        db.execute("INSERT INTO transfers(business_id, amount, state) VALUES (?, ?, ?)",
                                   (business_id, amount, state))
            # Successful acknowledgement is sent only after durable commit.
            if args.role == "receiver":
                self.reply(200, {"state": "CREDITED", "business_id": business_id})
                return
            if state == "SETTLED":
                self.reply(200, {"state": "SETTLED", "business_id": business_id})
                return
            request = urllib.request.Request(args.peer + "/credit", data=json.dumps(body).encode("utf-8"),
                                             headers={"Content-Type": "application/json"}, method="POST")
            try:
                with urllib.request.urlopen(request, timeout=3) as response:
                    receipt = json.loads(response.read())
                # Confirm again after an acknowledged response; this masks the
                # duplicate in the normal case, but not at the dropped-response
                # checkpoint that the observer has already retained.
                with urllib.request.urlopen(request, timeout=3) as confirmation:
                    confirmation.read()
                if receipt.get("state") != "CREDITED" or receipt.get("business_id") != business_id:
                    raise ValueError("receiver receipt does not match the pending transfer")
            except Exception as exc:
                # No reversal or second debit: the receiver may already have
                # committed. PENDING is retained in the sender's own database.
                self.reply(503, {"state": "UNKNOWN", "error": type(exc).__name__})
                return
            with closing(sqlite3.connect(args.db, timeout=5)) as db, db:
                db.execute("UPDATE transfers SET state = 'SETTLED' WHERE id = ?", (transfer_id,))
            self.reply(200, {"state": "SETTLED", "business_id": business_id})

    server = HTTPServer(("127.0.0.1", 0), Handler)
    with args.ready_file.open("x", encoding="utf-8") as stream:
        json.dump({"host": "127.0.0.1", "port": server.server_port, "pid": os.getpid(), "role": args.role}, stream)
    try:
        server.serve_forever(poll_interval=0.05)
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
