"""Real controlled SQLite runs. Modes deliberately attack the experiment protocol."""
import hashlib
import json
from pathlib import Path
import platform
import sqlite3
import subprocess
import sys

candidate, output, request_path, mode = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4]
request = json.loads(request_path.read_text(encoding="utf-8"))
facts, validity, raw = {}, {}, []
completed = True
for trial in ("first", "second"):
    for arm in ("baseline", "intervention"):
        if mode == "omit-trial" and trial == "second":
            continue
        name = trial + "_" + arm
        database = output / (name + ".sqlite")
        currency = "USD" if mode == "confounded" and arm == "intervention" else "CNY"
        count = 2 if arm == "intervention" and mode != "no-stimulus" else 1
        with sqlite3.connect(database) as db:
            db.execute("CREATE TABLE account(balance INTEGER NOT NULL)")
            db.execute("INSERT INTO account VALUES (0)")
            db.execute("CREATE TABLE receipts(request_id TEXT, amount INTEGER, currency TEXT)")
            initial = db.execute("SELECT balance FROM account").fetchone()[0]
        command = [sys.executable, "-I", str(candidate / "candidate.py"), str(database), "payment-1", "7", currency, str(count)]
        process = subprocess.run(command, capture_output=True, text=True, timeout=10)
        with sqlite3.connect(database) as db:
            balance = db.execute("SELECT balance FROM account").fetchone()[0]
            rows = db.execute("SELECT request_id, amount, currency FROM receipts ORDER BY rowid").fetchall()
        fact = {
            "candidate_sha256": request["candidate_sha256"], "attempt_id": request["attempt_id"],
            "tools_sha256": request["tools_sha256"],
            "input": {"amount": 7, "currency": currency, "initial_balance": initial, "replays": count},
            "environment": {"python": platform.python_version(), "sqlite": sqlite3.sqlite_version,
                            "candidate_file_sha256": hashlib.sha256((candidate / "candidate.py").read_bytes()).hexdigest()},
            "runtime": {"exit_code": process.returncode},
            "outcome": {"balance": balance, "ledger_matches_rows": balance == sum(row[1] for row in rows)},
            "mechanism": {"same_request_rows": sum(row[0] == "payment-1" for row in rows)},
        }
        if mode == "missing-mechanism":
            fact.pop("mechanism")
        if mode == "stale-attempt" and arm == "intervention":
            fact["attempt_id"] = "previous-attempt"
        log = name + ".json"
        (output / log).write_text(json.dumps({"command": command, "rows": rows, "facts": fact,
            "stdout": process.stdout, "stderr": process.stderr}, indent=2), encoding="utf-8")
        raw.extend([log, database.name])
        facts[name], validity[name] = fact, process.returncode == 0
        completed = completed and process.returncode == 0
facts["run_count"], validity["run_count"] = len(facts), True
(output / "response.json").write_text(json.dumps({"facts": facts, "fact_validity": validity,
    "execution_complete": completed, "raw_evidence": raw}), encoding="utf-8")
