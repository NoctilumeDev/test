"""Send the agreed requirements and recorded observations to the M adapter."""
from __future__ import annotations

import hashlib
from pathlib import Path

from veritrail.canonical import sha256_json
from veritrail.jsonio import read_stable_bytes
from . import exchange
from .artifacts import checked_path


def _file(attempt, name):
    data = read_stable_bytes(checked_path(attempt / name), label=name, max_bytes=32 * 1024 * 1024)
    return {"path": name, "sha256": hashlib.sha256(data).hexdigest()}


def _identity(contract, request):
    return dict(task_id=request["task_id"], object_id=contract["id"],
                version=request["candidate_sha256"], contract_sha256=request["contract_sha256"],
                run_id=request["attempt_id"])


def _question(check_id, request):
    return dict(check_id=check_id, tools_sha256=request["tools_sha256"], created_at=request["created_at"])


def begin(attempt, contract, request):
    root = attempt / "messages"
    root.mkdir()
    ids = _identity(contract, request)
    exchange.save(root / "requirements.json", exchange.make(
        "requirements", **ids, data={"contract": contract}, evidence=[_file(attempt, "contract.json")]))
    questions = {}
    for check in contract["checks"]:
        key = check["id"]
        question = exchange.make("check_request", **ids, data=_question(key, request),
                                 evidence=[_file(attempt, "request.json")])
        exchange.save(root / f"request-{key}.json", question)
        questions[key] = question
    return questions


def _missing(item):
    return ([] if item["execution_complete"] else ["execution_complete"]) + [
        "facts." + k for k in sorted(item["facts"]) if item["fact_validity"].get(k) is not True]


def observed(attempt, observations, questions):
    original = _file(attempt, "observations.json")
    for key, item in observations.items():
        message = exchange.reply(questions[key], "findings", {"check_id": key, "observation": item},
                                 missing=_missing(item), evidence=[original])
        exchange.save(attempt / "messages" / f"findings-{key}.json", message)


def _result(attempt, report, identity, recorded_at=None):
    return exchange.make("verdict", **identity, recorded_at=recorded_at,
                         data={k: report[k] for k in ("verdict", "execution_status", "rule_results")},
                         evidence=[_file(attempt, "acceptance/acceptance-report.json")],
                         missing=report["missing_evidence"])


def _check_reply(directory, question, observation):
    """Compare the retained checker reply with the facts actually sent to M."""
    from .agents import verify_command_input
    from .artifacts import tree_identity
    verify_command_input(directory, question)
    reply = exchange.load(directory / "response.json", event="observation", parent=question)
    data = reply["data"]
    for field in ("facts", "fact_validity", "execution_complete"):
        if sha256_json(data[field]) != sha256_json(observation[field]):
            raise ValueError("The tool response differs from the retained observation")
    files = tree_identity(directory)["files"]
    claimed = {item["path"]: item["sha256"] for item in reply["evidence"]}
    raw = observation["raw_evidence"]
    if ([item["path"] for item in raw] != data["raw_evidence"]
            or any(files.get(item["path"]) != item["sha256"]
                   or claimed.get(item["path"], item["sha256"]) != item["sha256"] for item in raw)):
        raise ValueError("The tool response refers to different evidence")


def decided(attempt, contract, request):
    from .reconcile import load_record
    source = load_record(attempt / "acceptance" / "acceptance-report.json")
    exchange.save(attempt / "messages" / "verdict.json", _result(attempt, source, _identity(contract, request)))


def inputs(attempt: Path, contract, request, observations, *, source=None):
    """Use messages for verification. Compare them with originals, even on replay."""
    ids = _identity(contract, request)
    root = checked_path(attempt / "messages")
    requirements = exchange.load(root / "requirements.json", event="requirements")
    frozen = requirements["data"]["contract"]
    if (any(requirements[k] != value for k, value in ids.items()) or requirements["missing"]
            or requirements["evidence"] != [_file(attempt, "contract.json")]
            or sha256_json(frozen) != sha256_json(contract)):
        raise ValueError("Requirements message differs from this contract")
    original = _file(attempt, "observations.json")
    request_file = _file(attempt, "request.json")
    received = {}
    expected = {"requirements.json"}
    for check in frozen["checks"]:
        key = check["id"]
        filename = f"request-{key}.json"
        expected.add(filename)
        question = exchange.load(root / filename, event="check_request")
        if (any(question[k] != value for k, value in ids.items())
                or question["data"] != _question(key, request) or question["missing"]
                or question["evidence"] != [request_file]):
            raise ValueError("Check request does not match this run")
        if key not in observations:
            continue  # Interrupted runs may have no response for a required check.
        filename = f"findings-{key}.json"
        expected.add(filename)
        message = exchange.load(root / filename, event="findings", parent=question)
        received[key] = message["data"]["observation"]
        if check["adapter"].get("protocol") == exchange.PROTOCOL and "error" not in received[key]:
            _check_reply(attempt / "checks" / key, question, received[key])
        if message["evidence"] != [original] or message["missing"] != _missing(received[key]):
            raise ValueError("Recorded evidence or missing facts differ")
    if sha256_json(received) != sha256_json(observations):
        raise ValueError("Observation messages differ from the retained observations")
    if source is not None:
        expected.add("verdict.json")
        decision = exchange.load(root / "verdict.json", event="verdict")
        if decision != _result(attempt, source, ids, decision["recorded_at"]):
            raise ValueError("Verdict message differs from the original M report")
    if expected != {p.name for p in root.iterdir()}:
        raise ValueError("Missing or unexpected messages for this run")
    return frozen, received
