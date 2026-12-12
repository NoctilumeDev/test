"""Yanji public messages. Validation checks content, never the sender's identity."""
from __future__ import annotations

import copy
from datetime import datetime, timezone
import json
import re
from pathlib import Path, PureWindowsPath

from veritrail.canonical import sha256_json

PROTOCOL = "yanji-message/1"
_TEXT = {"type": "string", "pattern": r"\S"}
_HASH = {"type": "string", "pattern": "^[0-9a-f]{64}$", "maxLength": 64}
_TIME = {"type": "string", "format": "date-time",
         "pattern": r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{1,6})?(Z|\+00:00)$"}
_OBJECT = {"type": "object"}
_BOOL = {"type": "boolean"}
_NULL = {"type": "null"}


def _object(**fields):
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


def _array(item, minimum=0):
    return {"type": "array", "items": item, "minItems": minimum}


def _either(*choices):
    return {"anyOf": list(choices)}


def _optional(field):
    return _either(field, _NULL)


def _constant(value):
    return {"const": value}


_DECISION = {"enum": ["PASS", "FAIL", "PENDING", "INCONCLUSIVE"]}
_REPLIES = {"agent_reply": "assignment", "observation": "check_request",
            "findings": "check_request", "confirmation": "draft"}
# Each event selects one payload. Domain facts stay inside that payload.
_EVENTS = {
    "requirements": ("contract", "host", _object(contract=_OBJECT)),
    "draft": ("contract", "author", _object(intent=_TEXT, contract=_OBJECT, context=_OBJECT)),
    "confirmation": ("authorization", "operator", _object(decision=_constant("confirm_draft"))),
    "revision_authorization": ("authorization", "operator", _object(authorization=_OBJECT)),
    "assignment": ("contract", "host", _object(order=_OBJECT)),
    "agent_reply": ("claim", "agent", _either(
        _object(action=_constant("candidate")),
        _object(action=_constant("ask"), questions=_array(_TEXT, 1)),
        _object(action=_constant("blocked"), reason=_TEXT))),
    "check_request": ("action", "host", _object(check_id=_TEXT, tools_sha256=_HASH, created_at=_TIME)),
    "observation": ("observation", "checker", _object(
        check_id=_TEXT, facts=_OBJECT, fact_validity={"type": "object", "additionalProperties": _BOOL},
        execution_complete=_BOOL, raw_evidence=_array(_TEXT))),
    "findings": ("observation", "host", _object(check_id=_TEXT, observation=_OBJECT)),
    "verdict": ("verdict", "yanji", _object(verdict=_DECISION, execution_status=_TEXT,
                                            rule_results=_array(_OBJECT))),
    "received": ("observation", "delivery", _object(
        attempt_id=_optional(_TEXT), m_verdict=_optional(_either(_DECISION, _constant("UNAVAILABLE"))),
        execution_status=_optional(_TEXT), delivery_eligible=_optional(_BOOL), reasons=_array(_TEXT))),
    "export": ("action", "delivery", _object(attempt_id=_optional(_TEXT), status=_TEXT, published=_BOOL,
                                            destination=_TEXT, receipt_sha256=_optional(_HASH))),
    "reconciliation": ("observation", "reconciler", _object(report=_OBJECT)),
}


def _shape(event):
    kind, source, payload = _EVENTS[event]
    return _object(
        schema_version=_constant(PROTOCOL), kind=_constant(kind), event=_constant(event),
        task_id=_TEXT, object_id=_TEXT,
        version=_HASH if event in {"check_request", "observation", "findings", "verdict"} else _optional(_HASH),
        contract_sha256=_optional(_HASH) if event == "reconciliation" else _HASH, run_id=_TEXT,
        source=_constant(source), recorded_at=_TIME, reply_to=_HASH if event in _REPLIES else _NULL,
        missing=_array(_TEXT), evidence=_array(_object(path=_TEXT, sha256=_HASH)), data=payload, sha256=_HASH)


def schema():
    """Return a portable JSON Schema. Cross-record checks still require validate()."""
    shared = _shape("requirements")
    variant = ("kind", "event", "version", "contract_sha256", "source", "reply_to", "data")
    for field in variant:
        shared["properties"][field] = {}
    return copy.deepcopy({"$schema": "https://json-schema.org/draft/2020-12/schema",
                          "title": PROTOCOL, **shared, "oneOf": [
        {"properties": {k: _shape(event)["properties"][k] for k in variant}} for event in _EVENTS]})


def _check(value, spec, name):
    # Only the keywords used above. Do not interpret schemas from a sender.
    if "anyOf" in spec:
        for choice in spec["anyOf"]:
            try:
                _check(value, choice, name)
                return
            except ValueError:
                pass
        raise ValueError("Unexpected value or fields in " + name)
    if ("const" in spec and value != spec["const"]) or ("enum" in spec and value not in spec["enum"]):
        raise ValueError("Unexpected value in " + name)
    tag = spec.get("type")
    if tag is None:
        return
    if type(value) is not {"object": dict, "array": list, "boolean": bool, "string": str, "null": type(None)}[tag]:
        raise ValueError("Wrong type in " + name)
    if tag == "object":
        fields = spec.get("properties")
        if fields is not None and set(value) != set(fields):
            raise ValueError("Missing or unexpected fields in " + name)
        if fields is not None or "additionalProperties" in spec:
            for k, v in value.items():
                _check(v, fields[k] if fields is not None else spec["additionalProperties"], name + "." + k)
    elif tag == "array":
        if len(value) < spec["minItems"]:
            raise ValueError("Empty " + name)
        for item in value:
            _check(item, spec["items"], name + "[]")
    elif tag == "string":
        if "\x00" in value or not re.search(spec["pattern"], value) or len(value) > spec.get("maxLength", len(value)):
            raise ValueError("Invalid " + name)
        if spec.get("format") == "date-time":
            datetime.fromisoformat(value.replace("Z", "+00:00"))


def _relative(path):
    if (PureWindowsPath(path).drive or "\\" in path or ":" in path
            or any(part in {"", ".", ".."} for part in path.split("/"))):
        raise ValueError("Evidence paths must be relative to the recording directory")


def _contents(record):
    event, data = record["event"], record["data"]
    if len(set(record["missing"])) != len(record["missing"]):
        raise ValueError("Duplicate missing items")
    paths = [entry["path"] for entry in record["evidence"]]
    for path in paths:
        _relative(path)
    if len(set(paths)) != len(paths):
        raise ValueError("Duplicate evidence paths")
    if event in {"draft", "requirements", "assignment"}:
        from .contract import validate_contract
        body = data["order"] if event == "assignment" else data
        contract = validate_contract(body.get("contract"))
        if contract["id"] != record["object_id"] or sha256_json(contract) != record["contract_sha256"]:
            raise ValueError("Wrong contract or object")
        if event == "assignment" and body.get("task_id") != record["task_id"]:
            raise ValueError("Wrong task in work order")
    elif event == "observation":
        if set(data["facts"]) != set(data["fact_validity"]):
            raise ValueError("Each fact needs a validity flag")
        for path in data["raw_evidence"]:
            _relative(path)
        if len(set(data["raw_evidence"])) != len(data["raw_evidence"]):
            raise ValueError("Duplicate evidence names")
        if paths and sorted(paths) != sorted(data["raw_evidence"]):
            raise ValueError("Evidence names differ")
        if data["execution_complete"] and (record["missing"] or not all(data["fact_validity"].values())):
            raise ValueError("Incomplete checker response marked complete")
    elif event == "findings":
        row = data["observation"]
        if not (isinstance(row.get("facts"), dict) and isinstance(row.get("fact_validity"), dict)
                and type(row.get("execution_complete")) is bool
                and all(type(flag) is bool for flag in row["fact_validity"].values())):
            raise ValueError("Incomplete observation format")
    elif event == "revision_authorization":
        auth = data["authorization"]
        if (auth.get("task_id") != record["task_id"] or auth.get("proposal_id") != record["run_id"]
                or not isinstance(auth.get("signature"), str) or not re.fullmatch("[0-9a-f]{64}", auth["signature"])):
            raise ValueError("Wrong task, proposal or signature format")
    elif event == "reconciliation":
        report = data["report"]
        if (report.get("schema_version") != "yanji-reconciliation/1"
                or report.get("task_id") != record["task_id"] or not isinstance(report.get("findings"), list)):
            raise ValueError("Wrong reconciliation report")
        if (record["object_id"] != record["task_id"] or record["version"] is not None
                or record["contract_sha256"] is not None or record["recorded_at"] != report.get("generated_at")):
            raise ValueError("A history report must identify the whole task")
    elif event == "verdict":
        rows = data["rule_results"]
        ids = [row.get("id") for row in rows]
        if (any(not isinstance(k, str) or not k for k in ids) or len(ids) != len(set(ids))
                or any(row.get("status") not in ("PASS", "FAIL", "ERROR", "NOT_EVALUATED") for row in rows)):
            raise ValueError("Missing or duplicate rule ID or unknown status")
        # A failed prediction can help rule out a diagnosis. Keep these observations
        # visible without treating them as failed requirements.
        def contradicts_pass(row):
            diagnostic = row.get("category") == "ASSERTION" and row.get("severity") == "OBSERVATION"
            return row["status"] == "ERROR" or (row["status"] != "PASS" and not diagnostic)

        if data["verdict"] == "PASS" and (not ids or record["missing"] or any(
                contradicts_pass(row) for row in rows) or data["execution_status"] != "COMPLETED"):
            raise ValueError("PASS conflicts with the recorded checks")


def validate(message, *, event=None, parent=None):
    """Check one message. Consumers of replies must also pass the original request."""
    if (not isinstance(message, dict) or not isinstance(message.get("event"), str)
            or message["event"] not in _EVENTS or event is not None and message["event"] != event):
        raise ValueError("Unexpected message event")
    actual = message["event"]
    _check(message, _shape(actual), "message")
    if message["sha256"] != sha256_json({k: v for k, v in message.items() if k != "sha256"}):
        raise ValueError("Message digest mismatch")
    _contents(message)
    if parent is not None:
        if actual not in _REPLIES:
            raise ValueError("This message is not a reply")
        validate(parent, event=_REPLIES[actual])
        if (message["reply_to"] != parent["sha256"] or any(message[k] != parent[k] for k in _IDENTITY)
                or message["data"].get("check_id") != parent["data"].get("check_id")):
            raise ValueError("Reply does not match this request")
        if actual == "confirmation" and (parent["data"]["contract"]["open_questions"]
                                         or parent["missing"] or message["missing"]):
            raise ValueError("Resolve the missing information before confirming the draft")
    return message


_IDENTITY = ("task_id", "object_id", "version", "contract_sha256", "run_id")


def make(event, *, task_id, object_id, version, contract_sha256, run_id, data, missing=(),
         evidence=(), recorded_at=None, _parent=None):
    if event not in _EVENTS or (event in _REPLIES) != (_parent is not None):
        raise ValueError("Use a known event and reply() for replies")
    kind, source, _ = _EVENTS[event]
    record = dict(schema_version=PROTOCOL, kind=kind, event=event,
                  task_id=task_id, object_id=object_id, version=version,
                  contract_sha256=contract_sha256, run_id=run_id, source=source,
                  recorded_at=recorded_at if recorded_at is not None else
                  datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                  reply_to=None if _parent is None else _parent["sha256"], missing=list(missing),
                  evidence=copy.deepcopy(list(evidence)), data=copy.deepcopy(data))
    record["sha256"] = sha256_json(record)
    return validate(record, parent=_parent)


def reply(parent, event, data, *, missing=(), evidence=(), recorded_at=None):
    validate(parent)
    return make(event, **{k: parent[k] for k in _IDENTITY}, data=data, missing=missing,
                evidence=evidence, recorded_at=recorded_at, _parent=parent)


def load(path, **checks):
    from .reconcile import load_record
    return validate(load_record(Path(path)), **checks)


def save(path, message):
    from .artifacts import checked_path
    text = json.dumps(validate(message), ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    with checked_path(Path(path), exists=False).open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(text)
