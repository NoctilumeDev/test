"""Run two HTTP services and read their databases to check transfer behavior.

Use the receiver's database to check money received. A separate proxy forwards
the request and then drops the TCP response to test retries after a lost reply.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import http.client
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import time
from urllib.parse import urlsplit


candidate_suffix = ".py"
AMOUNT = 125
READY_TIMEOUT_SECONDS = 10.0
HTTP_TIMEOUT_SECONDS = 6.0


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _save(path: Path, value: object) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")


def _spawn_interpreter() -> Path:
    """Use the real interpreter, not the Windows venv redirector process.

    These reviewed fixtures and the proxy depend only on the standard library.
    A redirector's Popen PID would not own the HTTP server's actual process.
    """
    executable = sys.executable
    if os.name == "nt" and sys.prefix != sys.base_prefix:
        executable = getattr(sys, "_base_executable", None)
        if not executable or Path(executable).resolve() == Path(sys.executable).resolve():
            raise RuntimeError("Windows venv did not identify a distinct real interpreter")
    interpreter = Path(executable).resolve(strict=True)
    if not interpreter.is_file():
        raise RuntimeError("spawn interpreter is not an ordinary executable file")
    return interpreter


def identity() -> dict:
    spawn_interpreter = _spawn_interpreter()
    return {"protocol": "distributed-local-http/1", "observer_sha256": _sha(Path(__file__)),
            "python_version": sys.version, "python_executable_sha256": _sha(Path(sys.executable)),
            "spawn_python_path": str(spawn_interpreter), "spawn_python_sha256": _sha(spawn_interpreter),
            "sqlite_version": sqlite3.sqlite_version, "platform": sys.platform}


def _http(url: str, body: dict | None = None) -> tuple[dict, bytes]:
    parsed = urlsplit(url)
    if parsed.scheme != "http" or parsed.hostname != "127.0.0.1":
        raise ValueError("only owned IPv4 loopback HTTP endpoints are allowed")
    payload = None if body is None else json.dumps(body, sort_keys=True).encode("utf-8")
    record = {"url": url, "method": "GET" if body is None else "POST", "started_at": _now(),
              "request_sha256": None if payload is None else hashlib.sha256(payload).hexdigest(),
              "status": None, "transport_error": None, "timed_out": False}
    raw = b""
    connection = http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=HTTP_TIMEOUT_SECONDS)
    try:
        connection.request(record["method"], parsed.path or "/", body=payload,
                           headers={"Content-Type": "application/json"} if payload is not None else {})
        response = connection.getresponse()
        record.update(status=response.status, headers=list(response.getheaders()))
        raw = response.read(65537)
        if len(raw) > 65536:
            raise ValueError("response exceeds the bounded capture size")
    except Exception as exc:
        record.update(transport_error=type(exc).__name__ + ": " + str(exc),
                      timed_out=isinstance(exc, (TimeoutError, socket.timeout)))
    finally:
        connection.close()
    record.update(finished_at=_now(), response_sha256=hashlib.sha256(raw).hexdigest(), response_bytes=len(raw))
    return record, raw


def _capture_http(directory: Path, label: str, url: str, body: dict | None = None) -> dict:
    record, raw = _http(url, body)
    (directory / (label + ".body.bin")).write_bytes(raw)
    _save(directory / (label + ".http.json"), record)
    return record


def _snapshot(path: Path) -> dict:
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        balances = [list(row) for row in db.execute("SELECT id, balance FROM account ORDER BY id")]
        transfers = [dict(zip(("id", "business_id", "amount", "state"), row)) for row in db.execute(
            "SELECT id, business_id, amount, state FROM transfers ORDER BY id")]
        integrity = [row[0] for row in db.execute("PRAGMA integrity_check")]
        schema = [list(row) for row in db.execute(
            "SELECT type,name,sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY type,name")]
    return {"balances": balances, "transfers": transfers, "integrity_check": integrity, "schema": schema}


def _pair(sender: Path, receiver: Path) -> dict:
    return {"sender": _snapshot(sender), "receiver": _snapshot(receiver)}


def _start(command: list[str], directory: Path, label: str, ready: Path, owned: list[dict]) -> dict:
    stdout = stderr = None
    try:
        stdout = (directory / (label + ".stdout.txt")).open("xb")
        stderr = (directory / (label + ".stderr.txt")).open("xb")
        process = subprocess.Popen(command, cwd=directory, stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                                   creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    except BaseException:
        for stream in (stdout, stderr):
            if stream is not None:
                stream.close()
        raise
    run = {"process": process, "stdout": stdout, "stderr": stderr, "directory": directory,
           "record": {"label": label, "pid": process.pid, "command": command, "started_at": _now(),
                      "returncode": None, "reaped": False, "stop_reason": None}}
    owned.append(run)
    deadline = time.monotonic() + READY_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        if ready.is_file():
            try:
                value = json.loads(ready.read_text(encoding="utf-8"))
            except (FileNotFoundError, json.JSONDecodeError, UnicodeDecodeError):
                # File creation precedes JSON publication for the reviewed
                # fixtures. Keep waiting within the original deadline; a
                # present empty/partial receipt is not yet a readiness claim.
                pass
            else:
                if (not isinstance(value, dict) or value.get("host") != "127.0.0.1"
                        or value.get("pid") != process.pid or type(value.get("port")) is not int):
                    raise ValueError("ready receipt does not match the owned loopback process")
                if not 1 <= value["port"] <= 65535:
                    raise ValueError("invalid bound port")
                endpoint = "http://127.0.0.1:" + str(value["port"])
                health = _capture_http(directory, label + "-health", endpoint + "/health")
                if health["status"] != 200 or health["transport_error"] is not None or process.poll() is not None:
                    raise RuntimeError("owned service failed its real HTTP readiness probe")
                run["record"].update(endpoint=endpoint, ready_at=_now())
                return run
        if process.poll() is not None:
            raise RuntimeError(label + " exited before binding its HTTP endpoint")
        time.sleep(0.01)
    raise TimeoutError(label + " did not become ready")


def _stop(run: dict, reason: str) -> BaseException | None:
    if run.get("finished"):
        return None
    process, record = run["process"], run["record"]
    record["stop_reason"] = reason
    failure = None
    errors = []
    for _ in range(2):
        try:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=5)
            break
        except BaseException as exc:
            errors.append(type(exc).__name__ + ": " + str(exc))
            if failure is None:
                failure = exc
    record.update(returncode=process.poll(), reaped=process.returncode is not None, finished_at=_now())
    if errors:
        record["cleanup_errors"] = errors
    for name in ("stdout", "stderr"):
        try:
            run[name].close()
        except BaseException as exc:
            if failure is None:
                failure = exc
    try:
        _save(run["directory"] / (record["label"] + ".process.json"), record)
    except BaseException as exc:
        if failure is None:
            failure = exc
    run["finished"] = True
    return failure


def _closed(snapshot: dict, business_id: str) -> bool:
    sender, receiver = snapshot["sender"], snapshot["receiver"]
    return (sender["integrity_check"] == receiver["integrity_check"] == ["ok"]
            and sender["balances"] == [[1, 1000 - AMOUNT]] and receiver["balances"] == [[1, AMOUNT]]
            and len(sender["transfers"]) == len(receiver["transfers"]) == 1
            and all(rows[0]["business_id"] == business_id and rows[0]["amount"] == AMOUNT
                    for rows in (sender["transfers"], receiver["transfers"]))
            and sender["transfers"][0]["state"] == "SETTLED"
            and receiver["transfers"][0]["state"] == "CREDITED")


def _initial_state_valid(snapshot: dict) -> bool:
    sender, receiver = snapshot["sender"], snapshot["receiver"]
    return (sender["integrity_check"] == receiver["integrity_check"] == ["ok"]
            and sender["balances"] == [[1, 1000]] and receiver["balances"] == [[1, 0]]
            and sender["transfers"] == receiver["transfers"] == [])


def _checkpoint_consistent(snapshot: dict, business_id: str) -> bool:
    """Check every saved checkpoint, including failures hidden by a later repair.

    The sender may be debited before the receiver is credited. A recorded double
    credit still fails even if a retry later reverses it or deletes the extra row.
    We only know what happened at the recorded checkpoints, not between them.
    """
    sender, receiver = snapshot["sender"], snapshot["receiver"]
    sent, received = sender["transfers"], receiver["transfers"]
    if sender["integrity_check"] != ["ok"] or receiver["integrity_check"] != ["ok"]:
        return False
    if not (len(received) <= len(sent) <= 1):
        return False
    if sender["balances"] != [[1, 1000 - AMOUNT * len(sent)]] or receiver["balances"] != [[1, AMOUNT * len(received)]]:
        return False
    if any(row["business_id"] != business_id or row["amount"] != AMOUNT for row in sent + received):
        return False
    if any(row["state"] not in ("PENDING", "SETTLED") for row in sent) or any(row["state"] != "CREDITED" for row in received):
        return False
    return not sent or sent[0]["state"] != "SETTLED" or len(received) == 1


def observe(candidate: Path, output: Path) -> dict:
    candidate, output = Path(candidate).resolve(strict=True), Path(output).resolve()
    spawn_interpreter = str(_spawn_interpreter())
    output.mkdir(parents=True, exist_ok=False)
    source_sha = _sha(candidate)
    _save(output / "request.json", {"candidate_sha256": source_sha, "candidate": str(candidate),
           "identity": identity(), "started_at": _now(), "amount": AMOUNT})
    facts, validity, observations, processes, errors = {}, {}, {}, [], []
    cases = (("normal", "normal_closed_loop"), ("lost_response", "lost_response_idempotent"),
             ("crash_restart", "crash_restart_closed_loop"))
    for name, property_name in cases:
        directory = output / name; directory.mkdir()
        sender_db, receiver_db = directory / "sender.sqlite3", directory / "receiver.sqlite3"
        business_id = "transfer-" + name
        owned, http_attempts, snapshots = [], [], {}
        scenario_error = fatal = None
        crash_observed = False
        try:
            receiver = _start([spawn_interpreter, "-I", str(candidate), "--role", "receiver", "--db", str(receiver_db),
                               "--ready-file", str(directory / "receiver.ready.json")],
                              directory, "receiver", directory / "receiver.ready.json", owned)
            proxy_command = [spawn_interpreter, "-I", str(Path(__file__).resolve()), "--proxy-worker",
                             "--upstream", receiver["record"]["endpoint"], "--ready-file", str(directory / "proxy.ready.json"),
                             "--events", str(directory / "proxy.events.jsonl")]
            if name != "normal":
                proxy_command.append("--drop-once")
            proxy = _start(proxy_command, directory, "proxy", directory / "proxy.ready.json", owned)
            sender_command = [spawn_interpreter, "-I", str(candidate), "--role", "sender", "--db", str(sender_db),
                              "--peer", proxy["record"]["endpoint"], "--ready-file", str(directory / "sender.ready.json")]
            sender = _start(sender_command, directory, "sender", directory / "sender.ready.json", owned)
            snapshots["before"] = _pair(sender_db, receiver_db)
            payload = {"business_id": business_id, "amount": AMOUNT}
            http_attempts.append(_capture_http(directory, "first", sender["record"]["endpoint"] + "/pay", payload))
            snapshots["after_first"] = _pair(sender_db, receiver_db)
            if name == "crash_restart":
                was_alive = sender["process"].poll() is None
                stop_failure = _stop(sender, "INJECTED_SENDER_PROCESS_CRASH_AFTER_LOST_RESPONSE")
                if stop_failure is not None:
                    raise stop_failure
                crash_observed = was_alive and sender["record"]["reaped"] and sender["record"]["returncode"] != 0
                restart_command = sender_command[:-1] + [str(directory / "sender-restarted.ready.json")]
                sender = _start(restart_command, directory, "sender-restarted", directory / "sender-restarted.ready.json", owned)
                snapshots["after_restart_before_retry"] = _pair(sender_db, receiver_db)
            if name != "normal":
                http_attempts.append(_capture_http(directory, "retry", sender["record"]["endpoint"] + "/pay", payload))
            snapshots["after_requests"] = _pair(sender_db, receiver_db)
        except Exception as exc:
            scenario_error = {"scenario": name, "type": type(exc).__name__, "message": str(exc)}
        except BaseException as exc:
            fatal = exc
        finally:
            for run in reversed(owned):
                try:
                    failure = _stop(run, "OBSERVER_SCENARIO_CLEANUP")
                    if failure is not None and fatal is None:
                        if isinstance(failure, Exception):
                            cleanup_error = {"scenario": name, "type": type(failure).__name__, "message": str(failure)}
                            if scenario_error is None:
                                scenario_error = cleanup_error
                            else:
                                errors.append(cleanup_error)
                        else:
                            fatal = failure
                except BaseException as exc:
                    if fatal is None:
                        fatal = exc
            processes.extend(run["record"] for run in owned)
        if fatal is not None:
            try:
                _save(output / "aborted.json", {"scenario": name, "type": type(fatal).__name__,
                       "execution_complete": False, "processes": processes})
            except Exception:
                pass
            raise fatal
        try:
            snapshots["after_cleanup"] = _pair(sender_db, receiver_db)
        except Exception as exc:
            snapshot_error = {"scenario": name, "type": type(exc).__name__, "message": str(exc)}
            if scenario_error is None:
                scenario_error = snapshot_error
            else:
                errors.append(snapshot_error)
        if scenario_error is not None:
            errors.append(scenario_error)
        events_path = directory / "proxy.events.jsonl"
        try:
            events = [json.loads(line) for line in events_path.read_text(encoding="utf-8").splitlines()] if events_path.is_file() else []
        except Exception as exc:
            events = []
            errors.append({"scenario": name, "type": type(exc).__name__, "message": str(exc)})
            scenario_error = errors[-1]
        dropped = [event for event in events if event.get("phase") == "RESPONSE_DROPPED_AFTER_UPSTREAM_RESPONSE"
                   and event.get("business_id") == business_id and event.get("upstream_status") == 200]
        first_receiver = snapshots.get("after_first", {}).get("receiver", {})
        committed_before_retry = any(row["business_id"] == business_id and row["amount"] == AMOUNT
                                     and row["state"] == "CREDITED" for row in first_receiver.get("transfers", []))
        expected_processes, expected_requests = (3, 1) if name == "normal" else (4 if name == "crash_restart" else 3, 2)
        valid = (scenario_error is None and len(owned) == expected_processes and len(http_attempts) == expected_requests
                 and all(record["status"] is not None and record["transport_error"] is None for record in http_attempts)
                 and all(run["record"]["reaped"] and not run["record"].get("cleanup_errors") for run in owned)
                 and all(phase in snapshots for phase in ("before", "after_first", "after_requests", "after_cleanup")))
        valid = valid and _initial_state_valid(snapshots["before"])
        if name != "normal":
            valid = valid and len(dropped) == 1 and committed_before_retry
        if name == "crash_restart":
            valid = valid and crash_observed and "after_restart_before_retry" in snapshots
        checkpoint_consistency = {
            phase: _checkpoint_consistent(snapshot, business_id)
            for phase, snapshot in snapshots.items() if phase != "before"
        }
        validity[property_name] = bool(valid)
        if valid:
            facts[property_name] = (_closed(snapshots["after_cleanup"], business_id)
                                    and http_attempts[-1]["status"] == 200
                                    and all(checkpoint_consistency.values()))
        observations[name] = {"business_id": business_id, "snapshots": snapshots,
                              "http_attempts": http_attempts, "proxy_events": events,
                              "crash_observed": crash_observed, "committed_before_retry": committed_before_retry,
                              "checkpoint_consistency": checkpoint_consistency}
        _save(directory / "observation.json", observations[name])
    facts["measurements"] = {name: value["snapshots"].get("after_cleanup") for name, value in observations.items()}
    _save(output / "processes.json", processes)
    _save(output / "observations.json", observations)
    _save(output / "errors.json", errors)
    artifacts = [{"path": path.relative_to(output).as_posix(), "bytes": path.stat().st_size, "sha256": _sha(path)}
                 for path in sorted(output.rglob("*")) if path.is_file()]
    _save(output / "manifest.json", {"candidate_sha256": source_sha, "artifacts": artifacts})
    result = {"facts": facts, "fact_validity": validity,
              "execution_complete": all(validity.values()) and not errors and _sha(candidate) == source_sha,
              "observations": {"manifest": "manifest.json", "processes": "processes.json",
                               "snapshots": "observations.json", "errors": "errors.json"}}
    _save(output / "result.json", result)
    return result


def _proxy_main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--proxy-worker", action="store_true", required=True)
    parser.add_argument("--upstream", required=True)
    parser.add_argument("--ready-file", type=Path, required=True)
    parser.add_argument("--events", type=Path, required=True)
    parser.add_argument("--drop-once", action="store_true")
    args = parser.parse_args()
    dropped = False

    def append(value: dict) -> None:
        with args.events.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(value, sort_keys=True) + "\n")
            stream.flush()
            os.fsync(stream.fileno())

    class Proxy(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            body = b'{"role":"observer-proxy"}'
            self.send_response(200 if self.path == "/health" else 404)
            self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

        def do_POST(self) -> None:
            nonlocal dropped
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 65536 or self.path != "/credit":
                self.send_error(400); return
            raw = self.rfile.read(length)
            payload = json.loads(raw)
            record, response = _http(args.upstream + "/credit", payload)
            event = {"business_id": payload.get("business_id"), "observed_at": _now(),
                     "upstream_status": record["status"], "upstream_transport_error": record["transport_error"],
                     "request_sha256": hashlib.sha256(raw).hexdigest(),
                     "response_sha256": hashlib.sha256(response).hexdigest()}
            if args.drop_once and not dropped and record["status"] == 200 and record["transport_error"] is None:
                dropped = True
                event["phase"] = "RESPONSE_DROPPED_AFTER_UPSTREAM_RESPONSE"
                append(event)
                self.close_connection = True
                try:
                    self.connection.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                self.connection.close()
                return
            event["phase"] = "RESPONSE_FORWARDED"
            append(event)
            self.send_response(record["status"] or 502)
            self.send_header("Content-Length", str(len(response))); self.end_headers(); self.wfile.write(response)

    server = HTTPServer(("127.0.0.1", 0), Proxy)
    _save(args.ready_file, {"host": "127.0.0.1", "port": server.server_port, "pid": os.getpid(), "role": "observer-proxy"})
    try:
        server.serve_forever(poll_interval=0.05)
    finally:
        server.server_close()


if __name__ == "__main__":
    _proxy_main()
