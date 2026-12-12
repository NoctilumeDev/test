"""Compare saved delivery records and, only on request, the exported bytes."""
from __future__ import annotations

import os
from pathlib import Path
import re

from veritrail.canonical import sha256_bytes, sha256_json
from veritrail.errors import VeriTrailError
from veritrail.jsonio import load_json_object_bytes, read_stable_bytes

from . import exchange
from .artifacts import checked_path, tree_identity
from .proof import _id
from .trace import DELIVERY_FILES, delivery_message


_SOURCE = DELIVERY_FILES["verdict"]
_BUNDLE = "source/acceptance-bundle-manifest.json"
_VERDICTS = ("PASS", "FAIL", "PENDING", "INCONCLUSIVE")
_ERRORS = (OSError, ValueError, TypeError, KeyError, RecursionError, VeriTrailError)
_COORDINATES = ("schema_version", "task_id", "delivery_id", "attempt_id",
                "contract_sha256", "contract_revision", "destination")


def _digest(value):
    return isinstance(value, str) and bool(re.fullmatch("[a-f0-9]{64}", value))


def _same(a, b):
    return sha256_json(a) == sha256_json(b)


def destination_names(selected: Path):
    """Check aliases only for a path the caller explicitly selected."""
    yield os.path.normcase(os.path.abspath(selected))
    try:
        # Windows can give the same directory both a long name and an 8.3 name.
        # checked_path rejects links before expanding the caller's spelling.
        yield os.path.normcase(checked_path(selected, exists=False))
    except (OSError, ValueError):
        return


def _explicit(recorded, destinations):
    # Even resolving an archived path could access a remote share. Always
    # return the caller's path and check it again when reading the files.
    if isinstance(recorded, str):
        return next((Path(p) for p in destinations
                     if os.path.normcase(recorded) in destination_names(p)), None)


def _bytes(path):
    return read_stable_bytes(checked_path(path), label=path.name, max_bytes=32 * 1024 * 1024)


class _Records:
    def __init__(self, path):
        self.path = path
        self.issues = []
        self.hashes = {}

    def issue(self, code, file, zh, en):
        self.issues.append({"code": "DELIVERY_" + code, "file": file, "zh": zh, "en": en})

    def read(self, name, required=True):
        try:
            file = checked_path(self.path / name, exists=False)
            if not file.exists():
                if required:
                    self.issue("MISSING_FILE", name, f"缺少交付记录 {name}。", f"Missing delivery record {name}.")
                return {}
            raw = _bytes(file)
            self.hashes[name] = sha256_bytes(raw)
            record = load_json_object_bytes(raw, name=name, label=name)
            sha256_json(record)
            if not record:
                raise ValueError
            return record
        except _ERRORS:
            self.issue("UNREADABLE_FILE", name, f"无法可靠读取交付记录 {name}。",
                       f"Could not safely read delivery record {name}.")
            return {}

    def event(self, event, record, finished=False):
        file = "outcome.json" if finished else "request.json"
        if not isinstance(event, dict):
            self.issue("MISSING_EVENT", file, "任务历史中缺少这次交付的结束记录。" if finished else "任务历史中缺少这次交付的请求。",
                       "Task history is missing the delivery outcome." if finished else "Task history is missing the delivery request.")
            return
        if (event.get("delivery_id") != self.path.name or not record
                or event.get("outcome_sha256" if finished else "request_sha256") != sha256_json(record)):
            self.issue("EVENT_MISMATCH", file, "任务历史与交付记录不一致。",
                       "The delivery record disagrees with task history.")
        if finished:
            for name, key in ((_SOURCE, "source_sha256"), ("received.json", "received_sha256")):
                if key not in event or event[key] != self.hashes.get(name):
                    self.issue("HASH_MISMATCH", name, "这份记录与交付结束时保存的文件摘要对不上。",
                               "This record does not match the file digest saved at the end of delivery.")

    def messages(self, request, finished, source, received, outcome):
        # A missing end event is reported separately. Still compare each
        # message with its original, without claiming a file hash mismatch.
        has_end = isinstance(finished, dict)
        end = finished if has_end else {}
        saved = end.get("message_sha256")
        originals = {_SOURCE: source, "received.json": received, "outcome.json": outcome}
        try:
            root = checked_path(self.path / "messages", exists=False)
            if ("message_protocol" not in request and "message_sha256" not in end
                    and "messages_recorded_at" not in end and not root.exists()):
                return  # Older versions did not write messages.
            expected = {event for event, name in DELIVERY_FILES.items() if originals[name]}
            if (request.get("message_protocol") != exchange.PROTOCOL
                    or (has_end and (not isinstance(saved, dict) or set(saved) != expected))
                    or {p.name for p in root.iterdir()} != {f"{event}.json" for event in expected}):
                raise ValueError
        except _ERRORS:
            self.issue("MESSAGE_SET", "messages", "交付消息缺失、多出，或与交付记录对不上。",
                       "Delivery messages are missing, unexpected or inconsistent with the records.")
        for event, original in DELIVERY_FILES.items():
            if not originals[original]:
                continue
            name = f"messages/{event}.json"
            message = self.read(name)
            if not message:
                continue
            try:
                exchange.validate(message, event=event)
                if has_end and (not isinstance(saved, dict) or self.hashes[name] != saved.get(event)
                                or message["recorded_at"] != end["messages_recorded_at"]):
                    raise ValueError
                expected_message = delivery_message(event, request, originals, self.hashes, message["recorded_at"])
                if (not _same(message, expected_message)
                        or (event == "verdict" and source["plan"]["id"] != _id("contract-", message["object_id"]))):
                    raise ValueError
            except _ERRORS:
                self.issue("MESSAGE_MISMATCH", name, "这条消息与交付时保存的原始记录对不上。",
                           "This message differs from the original delivery records.")

    def source_bundle(self):
        bundle = self.read(_BUNDLE)
        try:
            expected = {row["path"]: row["sha256"] for row in bundle["files"]}
            actual = tree_identity(self.path / "source")["files"]
            actual.pop("acceptance-bundle-manifest.json")
            if (bundle["acceptance_id"] != self.path.name or len(expected) != len(bundle["files"])
                    or not expected or expected != actual
                    or expected.get("acceptance-report.json") != self.hashes.get(_SOURCE)):
                raise ValueError
        except _ERRORS:
            self.issue("BUNDLE_MISMATCH", _BUNDLE, "交付前保存的验收材料与清单不一致。",
                       "The files from the pre-delivery check differ from their manifest.")


def _artifact(path, expected):
    try:
        path = checked_path(path / "artifact", exists=False)
        if not path.exists():
            return "MISSING", None
        actual = tree_identity(path)
    except _ERRORS:
        return "UNREADABLE", None
    if not _digest(expected):
        return "UNREADABLE", actual
    return ("MATCH" if actual["sha256"] == expected else "CHANGED"), actual


def _readback(records, report, receipt, expected, destinations):
    issue = records.issue
    target = _explicit(report["destination"], destinations)
    if report["published"] is False:
        # A blocked request can name an existing export from a different
        # delivery. Only an identical staged receipt links it to this one.
        if target is None or not receipt:
            return "NOT_PUBLISHED"
        try:
            file = checked_path(target / "receipt.json", exists=False)
            if not file.exists() or sha256_bytes(_bytes(file)) != records.hashes.get("receipt.json"):
                return "NOT_PUBLISHED"
        except _ERRORS:
            issue("TARGET_RECEIPT_UNREADABLE", "receipt.json", "无法核对指定目录中的收据。",
                  "Could not check the receipt in the selected directory.")
            return "UNREADABLE"
        issue("PUBLICATION_MISMATCH", "outcome.json", "记录写着没有导出，但交付目录里有这次的收据。",
              "The record says nothing was exported, but the destination has this delivery's receipt.")
    if target is None:
        if report["published"]:
            issue("NOT_REQUESTED", "outcome.json", "交付记录显示已导出。未指定这个目录，尚未核对实际文件。",
                  "The export was recorded. Its files were not checked because this directory was not selected.")
        return "NOT_REQUESTED"
    state, actual = _artifact(target, expected)
    if actual:
        report["actual_sha256"] = actual["sha256"]
    if state == "CHANGED":
        issue("ARTIFACT_MISMATCH", "outcome.json", "交付目录里的程序与验收时的版本不同。",
              "The exported program differs from the version checked.")
    elif state == "MISSING":
        issue("ARTIFACT_MISSING", "outcome.json", "在指定的交付目录里找不到程序。",
              "The program is missing from the selected export directory.")
    elif state == "UNREADABLE":
        issue("ARTIFACT_UNREADABLE", "outcome.json", "无法核对交付目录中的程序和验收时的版本。",
              "Could not compare the exported program to the version checked.")
    try:
        file = checked_path(target / "receipt.json", exists=False)
        if not file.exists():
            issue("TARGET_RECEIPT_MISSING", "receipt.json", "交付目录里没有收据。", "The export receipt is missing.")
            return "MISSING" if state == "MATCH" else state
        raw = _bytes(file)
        digest = report["actual_receipt_sha256"] = sha256_bytes(raw)
        if digest != records.hashes.get("receipt.json") or digest != report["receipt_sha256"] or not receipt:
            issue("TARGET_RECEIPT_MISMATCH", "receipt.json", "交付目录里的收据和留存记录对不上。",
                  "The export receipt does not match the saved delivery records.")
            return ("CHANGED" if receipt else "UNREADABLE") if state == "MATCH" else state
        if actual and receipt["candidate"]["files"] != actual["files"]:
            if state == "MATCH":
                issue("TARGET_FILES_MISMATCH", "receipt.json", "交付文件清单和收据对不上。",
                      "The exported files differ from the receipt inventory.")
                return "CHANGED"
    except _ERRORS:
        issue("TARGET_RECEIPT_UNREADABLE", "receipt.json", "无法可靠核对交付目录里的收据。",
              "Could not safely check the export receipt.")
        return "UNREADABLE" if state == "MATCH" else state
    return state


def _receipt_ok(receipt, report, attempt_request, digest):
    try:
        return (digest == report["receipt_sha256"] and _digest(digest)
                and receipt["task_id"] == report["task_id"] and receipt["attempt_id"] == report["attempt_id"]
                and _same(receipt["schema_version"], 1) and receipt["contract_sha256"] == report["contract_sha256"]
                and _same(receipt["contract_revision"], report["contract_revision"])
                and _same(receipt["request"], attempt_request)
                and receipt["request_sha256"] == sha256_json(attempt_request)
                and receipt["m_verdict"] == report["received_verdict"] == "PASS"
                and receipt["delivery_eligible"] is True and receipt["candidate"]["root"] == "artifact"
                and isinstance(receipt["candidate"]["files"], dict)
                and receipt["candidate"]["sha256"] == report["candidate_sha256"] == attempt_request["candidate_sha256"])
    except _ERRORS:
        return False


def _compare(records, report, attempt, source, received, started):
    issue = records.issue
    request = attempt.get("request") or {}
    expected = request.get("candidate_sha256")
    v, r = report["source_verdict"], report["received_verdict"]
    if report["attempt_id"] is not None or started or report["published"]:
        if (not request or request.get("task_id") != report["task_id"]
                or request.get("attempt_id") != report["attempt_id"] or not _digest(expected)
                or request.get("contract_sha256") != report["contract_sha256"]):
            issue("ATTEMPT_MISMATCH", "request.json", "找不到与交付请求相符的验收记录。",
                  "No saved check matches the delivery request.")
    if source:
        records.source_bundle()
        subject, plan = source.get("subject"), source.get("plan")
        if (not started or not v or source.get("acceptance_id") != report["delivery_id"]
                or not isinstance(subject, dict) or subject.get("version") != expected
                or subject.get("source_ref") != "sha256:" + str(expected)
                or not isinstance(plan, dict) or plan.get("sha256") != attempt.get("plan_sha256")
                or not _digest(plan.get("sha256")) or source.get("execution_status") != attempt.get("execution_status")
                or v != attempt.get("source_verdict")):
            issue("SOURCE_MISMATCH", _SOURCE, "交付前的验收报告与这次交付或原来的验收记录对不上。",
                  "The pre-delivery report does not match this delivery or the original check.")
    if received:
        if (not r or type(received.get("delivery_eligible")) is not bool
                or (received.get("delivery_eligible") and (r != "PASS" or received.get("reasons") != []
                    or received.get("execution_status") != "COMPLETED"))
                or (r == "UNAVAILABLE" and (started or received.get("delivery_eligible")))
                or (r != "UNAVAILABLE" and (not started or received.get("candidate_sha256") != expected
                    or not _same(received.get("request"), request)
                    or received.get("execution_status") != source.get("execution_status")))):
            issue("RECEIVED_MISMATCH", "received.json", "交付系统收到的检查记录与验收时的记录对不上。",
                  "The check details received by the delivery system do not match the verification records.")
    if v and r and v != r:
        issue("VERDICT_MISMATCH", "received.json", f"验迹给出 {v}，交付系统收到的却是 {r}。",
              f"Yanji reported {v}, but the delivery system received {r}.")
    if report["published"] and not (v == r == "PASS" and received.get("delivery_eligible") is True
                                    and source.get("execution_status") == "COMPLETED"):
        issue("PUBLISHED_WITHOUT_PASS", "outcome.json", "记录显示程序已经导出，但没有一致的验收通过记录。",
              "The export was recorded, but the checks do not show an agreed pass.")
    return request


def review_delivery(path: Path, task_id: str, attempts: dict[str, dict], requested: dict | None,
                    finished: dict | None, destinations: list[Path]) -> dict:
    """Read one delivery. A matching export says nothing about whether it passed."""
    path = Path(path)
    records = _Records(path)
    issue = records.issue
    request = records.read("request.json")
    outcome = records.read("outcome.json")
    started = outcome.get("verification_started") is True
    published = outcome.get("published")
    published = published if type(published) is bool else None
    source = records.read(_SOURCE, started or published is True)
    received = records.read("received.json", started or published is True)
    staged = published is True or outcome.get("receipt_sha256") is not None
    receipt = records.read("receipt.json", staged)
    records.event(requested, request)
    records.event(finished, outcome, finished=True)
    records.messages(request, finished, source, received, outcome)

    coordinates = {key: (request or outcome or received).get(key) for key in _COORDINATES}
    attempt_id = coordinates["attempt_id"]
    status = outcome.get("status")
    if (not re.fullmatch("delivery-[a-f0-9]{32}", path.name) or coordinates["delivery_id"] != path.name
            or coordinates["task_id"] != task_id or not _digest(coordinates["contract_sha256"])
            or type(coordinates["contract_revision"]) is not int
            or not isinstance(coordinates["destination"], str) or not coordinates["destination"]
            or not _same(coordinates["schema_version"], 1)
            or (attempt_id is not None and not isinstance(attempt_id, str))
            or any(record and not _same({k: record[k] for k in _COORDINATES if k in record}, coordinates)
                   for record in (request, outcome, received))):
        issue("IDENTITY_MISMATCH", "request.json", "交付编号、任务、验收轮次、合同版本或导出位置对不上。",
              "The delivery ID, task, check, contract version or destination does not match.")
    if outcome and (status not in ("DELIVERED", "BLOCKED", "ERROR", "INTERRUPTED") or published is None
                    or type(outcome.get("verification_started")) is not bool
                    or (outcome.get("staging") is not None and not isinstance(outcome["staging"], str))
                    or (status == "DELIVERED" and not published) or (status == "BLOCKED" and published)):
        issue("INVALID_OUTCOME", "outcome.json", "交付结果缺少关键信息或有矛盾。",
              "The delivery outcome is incomplete or inconsistent.")
    if status in ("ERROR", "INTERRUPTED"):
        issue("ERROR", "outcome.json", "交付报错或中断。请核对已导出的文件和可能留下的临时文件。",
              "Delivery failed or stopped. Check any exported or temporary files.")
    v, r = source.get("verdict"), received.get("m_verdict")
    report = {**coordinates, "task_id": task_id, "delivery_id": path.name,
              "status": status if isinstance(status, str) else None, "published": published,
              "attempt_id": attempt_id if isinstance(attempt_id, str) else None,
              "destination": coordinates["destination"] if isinstance(coordinates["destination"], str) else None,
              "source_verdict": v if v in _VERDICTS else None,
              "received_verdict": r if r in (*_VERDICTS, "UNAVAILABLE") else None,
              "candidate_sha256": outcome.get("candidate_sha256"), "receipt_sha256": outcome.get("receipt_sha256"),
              "actual_sha256": None, "actual_receipt_sha256": None,
              "staging": outcome.get("staging") if isinstance(outcome.get("staging"), str) else None,
              "staging_readback": None, "issues": records.issues}
    attempt = attempts.get(report["attempt_id"], {})
    original = _compare(records, report, attempt, source, received, started)
    if (staged or receipt or report["candidate_sha256"] is not None) and not _receipt_ok(
            receipt, report, original, records.hashes.get("receipt.json")):
        issue("RECEIPT_MISMATCH", "receipt.json", "保存的收据与验收版本或交付记录对不上。",
              "The saved receipt disagrees with the checked version or the delivery records.")
    expected = original.get("candidate_sha256")
    report["readback"] = _readback(records, report, receipt, expected, destinations)
    if report["staging"] and not published:
        staging = _explicit(report["staging"], destinations)
        if staging is None:
            report["staging_readback"] = "NOT_REQUESTED"
            issue("STAGING_NOT_REQUESTED", "outcome.json", "曾创建临时目录。未指定该目录，无法确认是否留下文件。",
                  "A temporary directory was created. It was not selected for inspection.")
        else:
            state, actual = _artifact(staging, expected)
            report["staging_readback"] = state
            report["staging_sha256"] = actual["sha256"] if actual else None
            if actual:
                issue("STAGING_REMAINS", "outcome.json", "临时目录里还留有程序文件。",
                      "Program files remain in the temporary directory.")
            elif state == "UNREADABLE":
                issue("STAGING_UNREADABLE", "outcome.json", "无法核对临时目录中的文件。",
                      "Could not inspect the temporary files.")
    return report
