"""Observe a bounded local SQLite experiment without trusting candidate verdicts.

The observer owns database initialization, barriers, fault injection, and readback.
This is not a sandbox for hostile programs or a production/network payment test.
"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time


AMOUNT = 125
INITIAL_BALANCE = 1000
PROCESS_TIMEOUT_SECONDS = 15.0
FAULT_MARKER = "OBSERVER_INJECTED_CREDIT_FAILURE"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write(path: Path, value: object) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")


def _initialize(path: Path, *, fault: bool = False) -> None:
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript("""
            CREATE TABLE accounts(account_id TEXT PRIMARY KEY, balance INTEGER NOT NULL);
            CREATE TABLE ledger(id INTEGER PRIMARY KEY, business_id TEXT NOT NULL, amount INTEGER NOT NULL);
            INSERT INTO accounts VALUES ('payer', 1000), ('merchant', 0);
        """)
        if fault:
            # The observer, not the candidate, introduces the failing DB action.
            db.executescript("""
                CREATE TRIGGER observer_credit_fault BEFORE UPDATE OF balance ON accounts
                WHEN OLD.account_id = 'merchant' AND NEW.balance > OLD.balance
                BEGIN SELECT RAISE(ABORT, 'OBSERVER_INJECTED_CREDIT_FAILURE'); END;
            """)


def _snapshot(path: Path) -> dict:
    # mode=ro prevents readback from accidentally creating a missing database.
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        accounts = dict(db.execute("SELECT account_id, balance FROM accounts ORDER BY account_id"))
        ledger = [dict(zip(("id", "business_id", "amount"), row)) for row in db.execute(
            "SELECT id, business_id, amount FROM ledger ORDER BY id"
        )]
        schema = [list(row) for row in db.execute(
            "SELECT type, name, sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY type, name"
        )]
        integrity = [row[0] for row in db.execute("PRAGMA integrity_check")]
    return {"accounts": accounts, "ledger": ledger, "schema": schema, "integrity_check": integrity}


def _launch(candidate: Path, directory: Path, label: str, db: Path, business_id: str,
            *, barrier: Path | None = None) -> dict:
    stdout_path, stderr_path = directory / (label + ".stdout.txt"), directory / (label + ".stderr.txt")
    command = [sys.executable, "-I", str(candidate), "--db", str(db),
               "--business-id", business_id, "--amount", str(AMOUNT)]
    if barrier is not None:
        command.extend(["--barrier", str(barrier), "--worker", label])
    started = time.monotonic()
    record = {"label": label, "command": command, "started_at": _now(),
              "stdout": stdout_path.relative_to(directory.parent).as_posix(),
              "stderr": stderr_path.relative_to(directory.parent).as_posix(),
              "timeout_seconds": PROCESS_TIMEOUT_SECONDS, "timed_out": False,
              "launch_error": None, "pid": None, "returncode": None,
              "aborted": None, "reaped": False}
    stdout = stderr = process = None
    try:
        stdout = stdout_path.open("xb")
        stderr = stderr_path.open("xb")
        process = subprocess.Popen(command, cwd=directory, stdin=subprocess.DEVNULL,
                                   stdout=stdout, stderr=stderr,
                                   creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    except BaseException as exc:
        record["launch_error"] = repr(exc)
        for stream in (stdout, stderr):
            if stream is not None:
                stream.close()
        if not isinstance(exc, OSError):
            record.update(aborted=type(exc).__name__, finished_at=_now())
            try:
                _write(directory / (label + ".process.json"), record)
            except Exception:
                pass  # Preserve the original launch interruption.
            raise
    else:
        record["pid"] = process.pid
    return {"process": process, "started": started, "record": record,
            "stdout_path": stdout_path, "stderr_path": stderr_path,
            "stdout_handle": stdout, "stderr_handle": stderr, "directory": directory}


def _finish(run: dict, *, force_timeout: bool = False, abort_reason: str | None = None) -> dict:
    process, record = run["process"], run["record"]
    if run.get("finished"):
        return record
    failure = None
    try:
        if process is not None:
            remaining = max(0.001, PROCESS_TIMEOUT_SECONDS - (time.monotonic() - run["started"]))
            try:
                if abort_reason is not None and process.poll() is None:
                    record["aborted"] = abort_reason
                elif force_timeout and process.poll() is None:
                    raise subprocess.TimeoutExpired(record["command"], PROCESS_TIMEOUT_SECONDS)
                else:
                    process.wait(timeout=remaining)
            except subprocess.TimeoutExpired:
                record["timed_out"] = True
    except BaseException as exc:
        failure = exc
        record["aborted"] = type(exc).__name__
        record["wait_error"] = repr(exc)
    finally:
        # Every exit, including KeyboardInterrupt/SystemExit and wait failures,
        # must terminate and reap this exact owned child before releasing logs.
        if process is not None:
            cleanup_errors = []
            for _ in range(2):
                try:
                    if process.poll() is None:
                        process.kill()
                    process.wait(timeout=5)
                    break
                except BaseException as exc:
                    cleanup_errors.append(repr(exc))
                    if failure is None:
                        failure = exc
            record["returncode"] = process.returncode
            record["reaped"] = process.returncode is not None
            if cleanup_errors:
                record["cleanup_errors"] = cleanup_errors
        for name in ("stdout_handle", "stderr_handle"):
            stream = run[name]
            if stream is not None:
                try:
                    stream.close()
                except BaseException as exc:
                    if failure is None:
                        failure = exc
        record.update(finished_at=_now(), elapsed_seconds=round(time.monotonic() - run["started"], 6))
        try:
            for name in ("stdout", "stderr"):
                if run[name + "_path"].is_file():
                    record[name + "_sha256"] = _hash(run[name + "_path"])
            _write(run["directory"] / (record["label"] + ".process.json"), record)
        except BaseException as exc:
            if failure is None:
                failure = exc
        run["finished"] = True
    if failure is not None:
        raise failure
    return record


def _finish_remaining(pending: list[dict], records: list[dict], cause: BaseException | None) -> None:
    """An interrupted sibling must not prevent cleanup of any other child."""
    failure = None
    for run in pending:
        try:
            if not run.get("finished"):
                _finish(run, abort_reason="SCENARIO_ABORTED")
        except BaseException as exc:
            if failure is None:
                failure = exc
        finally:
            records.append(run["record"])
    if cause is None and failure is not None:
        raise failure


def _paid_once(snapshot: dict, business_id: str) -> bool:
    return (snapshot["integrity_check"] == ["ok"]
            and snapshot["accounts"] == {"payer": INITIAL_BALANCE - AMOUNT, "merchant": AMOUNT}
            and len(snapshot["ledger"]) == 1
            and snapshot["ledger"][0]["business_id"] == business_id
            and snapshot["ledger"][0]["amount"] == AMOUNT)


def observe(candidate: Path, output: Path) -> dict:
    """Create a new evidence directory; run four finite scenarios and read SQLite.

    A true execution_complete means required processes/scenarios completed, not
    that the payment properties passed. Candidate output never supplies a verdict.
    """
    candidate, output = Path(candidate).resolve(strict=True), Path(output).resolve()
    if not candidate.is_file():
        raise ValueError("candidate must be a Python file")
    output.mkdir(parents=True, exist_ok=False)
    candidate_hash = _hash(candidate)
    _write(output / "request.json", {"candidate": str(candidate), "candidate_sha256": candidate_hash,
           "observer_sha256": _hash(Path(__file__)), "started_at": _now(), "amount": AMOUNT,
           "initial_balance": INITIAL_BALANCE, "python": sys.version, "sqlite": sqlite3.sqlite_version,
           "boundary": "LOCAL_SQLITE_TWO_PROCESSES_SIMULATED_ACK_LOSS_NOT_PRODUCTION_OR_NETWORK"})
    snapshots, records, databases, errors = {}, [], {}, []
    barrier_reached = False
    for name in ("normal", "concurrent", "lost_ack", "rollback"):
        directory = output / name
        directory.mkdir()
        db = directory / "ledger.sqlite3"
        databases[name] = db.relative_to(output).as_posix()
        business_id = "payment-" + name
        pending = []
        try:
            try:
                _initialize(db, fault=name == "rollback")
                before = _snapshot(db)
                scenario_records = []
                if name == "concurrent":
                    barrier = directory / "barrier"; barrier.mkdir()
                    for label in ("caller-a", "caller-b"):
                        # Retain ownership immediately, including before the
                        # second launch can fail or be interrupted.
                        pending.append(_launch(candidate, directory, label, db, business_id, barrier=barrier))
                    deadline = time.monotonic() + PROCESS_TIMEOUT_SECONDS
                    while time.monotonic() < deadline:
                        if all((barrier / (label + ".ready")).is_file() for label in ("caller-a", "caller-b")):
                            barrier_reached = all(run["process"] is not None and run["process"].poll() is None
                                                  for run in pending)
                            break
                        if any(run["process"] is None or run["process"].poll() is not None for run in pending):
                            break
                        time.sleep(0.01)
                    _write(directory / "barrier-observation.json", {"both_ready_and_alive": barrier_reached,
                           "observed_at": _now(), "pids": [run["record"]["pid"] for run in pending]})
                    (barrier / "release").write_text("release\n", encoding="utf-8")
                    for run in pending:
                        scenario_records.append(_finish(run, force_timeout=not barrier_reached))
                else:
                    pending.append(_launch(candidate, directory, "first", db, business_id))
                    scenario_records.append(_finish(pending[-1]))
                    if name == "lost_ack":
                        snapshots["lost_ack_after_first"] = _snapshot(db)
                        _write(directory / "ack-observation.json", {
                            "fault": "OBSERVER_DISCARDED_CALLER_ACK_AFTER_PROCESS_COMPLETION",
                            "raw_stdout_retained": scenario_records[0]["stdout"],
                            "caller_received_ack": False, "retry_business_id": business_id,
                            "observed_at": _now()})
                        pending.append(_launch(candidate, directory, "retry", db, business_id))
                        scenario_records.append(_finish(pending[-1]))
                after = _snapshot(db)
                snapshots[name] = {"before": before, "after": after, "business_id": business_id}
                _write(directory / "snapshot.json", snapshots[name])
            finally:
                _finish_remaining(pending, records, sys.exc_info()[1])
        except Exception as exc:
            errors.append({"scenario": name, "type": type(exc).__name__, "message": str(exc)})
        except BaseException as exc:
            try:
                _write(output / "aborted.json", {"scenario": name, "type": type(exc).__name__,
                       "message": str(exc), "execution_complete": False, "processes": records,
                       "observed_at": _now()})
            except Exception:
                pass  # Preserve cancellation even if retaining its receipt fails.
            raise
    rollback_runs = [r for r in records if Path(r["stdout"]).parent.name == "rollback"]
    fault_observed = bool(rollback_runs and rollback_runs[0]["returncode"] not in (None, 0)
                          and FAULT_MARKER in (output / rollback_runs[0]["stderr"]).read_text(encoding="utf-8", errors="replace"))
    scenario_validity = {}
    for name, count in (("normal", 1), ("concurrent", 2), ("lost_ack", 2), ("rollback", 1)):
        runs = [r for r in records if Path(r["stdout"]).parent.name == name]
        scenario_validity[name] = (
            name in snapshots and len(runs) == count
            and all(r["returncode"] is not None and r["launch_error"] is None
                    and r["reaped"] and not r["timed_out"] and not r["aborted"]
                    and not r.get("cleanup_errors") for r in runs)
        )
    scenario_validity["concurrent"] = scenario_validity["concurrent"] and barrier_reached
    scenario_validity["rollback"] = scenario_validity["rollback"] and fault_observed
    scenario_validity["lost_ack"] = (scenario_validity["lost_ack"]
        and "lost_ack_after_first" in snapshots
        and _paid_once(snapshots["lost_ack_after_first"], "payment-lost_ack"))
    complete = all(scenario_validity.values()) and not errors and _hash(candidate) == candidate_hash
    rollback = snapshots.get("rollback", {}).get("after", {})
    facts = {
        "normal_payment_consistent": "normal" in snapshots and _paid_once(snapshots["normal"]["after"], "payment-normal"),
        "concurrent_idempotent": "concurrent" in snapshots and _paid_once(snapshots["concurrent"]["after"], "payment-concurrent"),
        "lost_ack_retry_idempotent": "lost_ack" in snapshots and _paid_once(snapshots["lost_ack"]["after"], "payment-lost_ack")
            and _paid_once(snapshots.get("lost_ack_after_first", {}), "payment-lost_ack"),
        "rollback_atomic": rollback.get("accounts") == {"payer": INITIAL_BALANCE, "merchant": 0}
            and rollback.get("ledger") == [] and rollback.get("integrity_check") == ["ok"],
        "concurrency_overlapped": barrier_reached,
        "rollback_fault_observed": fault_observed,
        "measurements": {name: {"accounts": item["after"]["accounts"], "ledger_count": len(item["after"]["ledger"]),
                               "ledger": item["after"]["ledger"]}
                         for name, item in snapshots.items() if "after" in item},
    }
    _write(output / "runs.json", records)
    _write(output / "snapshots.json", snapshots)
    _write(output / "errors.json", errors)
    artifacts = [{"path": p.relative_to(output).as_posix(), "bytes": p.stat().st_size, "sha256": _hash(p)}
                 for p in sorted(output.rglob("*")) if p.is_file()]
    _write(output / "manifest.json", {"candidate_sha256": candidate_hash, "artifacts": artifacts})
    result = {"facts": facts, "scenario_validity": scenario_validity, "execution_complete": bool(complete),
              "observations": {"manifest": "manifest.json", "runs": "runs.json",
                               "snapshots": "snapshots.json", "databases": databases,
                               "errors": "errors.json"}}
    _write(output / "result.json", result)
    return result
