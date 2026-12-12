"""Compare one saved attempt with its frozen requirements and source report.

Only local, relative records are read. No external checker, candidate or task
store is started. Replaying M on saved values tests consistency only. The two
reported verdicts always come from the original files, never from replay.
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path

from veritrail.acceptance_evaluation import evaluate_acceptance
from veritrail.canonical import sha256_bytes, sha256_json
from veritrail.errors import VeriTrailError
from veritrail.evidence import import_evidence_document
from veritrail.jsonio import load_json_object_bytes, read_stable_bytes

from .artifacts import checked_path, tree_identity
from .method import compiled_obligations, report as method_report
from .proof import _id, build_evidence, make_plan


_SOURCE = "acceptance/acceptance-report.json"
_PLAN = "acceptance/sealed-acceptance-plan.json"
_MANIFEST = "acceptance/acceptance-evidence-manifest.json"
_BUNDLE = "acceptance/acceptance-bundle-manifest.json"
_ERRORS = (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError, VeriTrailError)


def _same(first, second):
    # Do not equate a JSON Boolean to 0 or 1.
    return sha256_json(first) == sha256_json(second)


class _Reader:
    def __init__(self, path):
        self.path = path
        self.issues = []
        self.files = {}
        try:
            self.files = tree_identity(path)["files"]
        except _ERRORS:
            self.issue("INVENTORY", ".", "无法安全核对这次检查的文件清单。",
                       "Could not safely check the files in this attempt.")

    def issue(self, code, name, zh, en):
        self.issues.append({"code": "ATTEMPT_" + code, "file": name, "zh": zh, "en": en})

    def read(self, name):
        # Names are constants here. Never follow a path supplied in a record.
        try:
            path = checked_path(self.path / name, exists=False)
            if not path.exists():
                self.issue("MISSING_FILE", name, f"缺少文件 {name}。", f"Missing file {name}.")
                return {}
            raw = read_stable_bytes(path, label=name, max_bytes=32 * 1024 * 1024)
            if self.files and sha256_bytes(raw) != self.files.get(name):
                self.issue("CHANGED", name, "核对过程中这份记录发生了变化。", "The record changed during review.")
                return {}
            value = load_json_object_bytes(raw, label=name, name=name)
            sha256_json(value)  # Reject non-finite numbers and invalid text.
            return value
        except _ERRORS:
            self.issue("UNREADABLE_FILE", name, f"无法可靠读取 {name}。", f"Could not safely read {name}.")
            return {}


def _inventory(reader, req, selection, receipt, bundle):
    inventory = reader.files.copy()
    inventory.pop("receipt.json", None)
    recorded = receipt.get("files")
    if recorded != inventory:
        recorded = recorded if isinstance(recorded, dict) else {}
        changed = sorted(key for key in inventory.keys() | recorded.keys() if inventory.get(key) != recorded.get(key))
        name = changed[0] if changed and changed[0] in inventory else "receipt.json"
        reader.issue("FILES_MISMATCH", name, "本次保存的文件与收据清单不一致。",
                     "The saved files differ from the receipt inventory.")
    try:
        actual = tree_identity(reader.path / "candidate")
        if not (actual["sha256"] == receipt["candidate"]["sha256"] == req["candidate_sha256"]
                and actual["files"] == receipt["candidate"]["files"]):
            raise ValueError
    except _ERRORS:
        reader.issue("CANDIDATE_MISMATCH", "candidate", "无法确认保存的程序就是当时检查的版本。",
                     "Could not match the saved program to the version checked.")
    try:
        identity = selection["identity"]
        sources = {k.removeprefix("tool-sources/"): v for k, v in inventory.items() if k.startswith("tool-sources/")}
        if not (sha256_json(identity) == selection["sha256"] == req["tools_sha256"] == receipt["tools_sha256"]
                and _same(identity["authorities"], selection["authorities"]) and sources == identity["sources"]):
            raise ValueError
    except _ERRORS:
        reader.issue("TOOLS_MISMATCH", "selection.json", "检查工具的记录与当时选定的版本对不上。",
                     "The checker records do not match the selected version.")
    try:
        bundle_files = {"acceptance/" + f["path"]: f["sha256"] for f in bundle["files"]}
        actual_files = {k: v for k, v in inventory.items() if k.startswith("acceptance/") and k != _BUNDLE}
        if (len(bundle_files) != len(bundle["files"]) or not bundle_files or bundle_files != actual_files
                or bundle["acceptance_id"] != _id("attempt-", reader.path.name)):
            raise ValueError
    except _ERRORS:
        reader.issue("BUNDLE_MISMATCH", _BUNDLE, "验迹保存的原始材料与清单不一致。",
                     "The original verification files do not match their manifest.")


def _check_evidence(reader, observations, manifest, plan, request, source):
    """Check projected observations against retained evidence without using reported paths for I/O."""
    imported = []
    declared = [spec["coordinates"]["check_id"] for spec in plan["observation_specs"]]
    if set(observations) - set(declared):
        raise ValueError
    for check in declared:
        if check not in observations:
            continue
        observation = observations[check]
        doc = build_evidence(plan, request, check, observation)
        imported.append(import_evidence_document(doc, _id("check-", check) + ".json"))
        for raw in observation.get("raw_evidence", []):
            if reader.files.get("checks/" + check + "/" + raw["path"]) != raw["sha256"] or not raw["sha256"]:
                raise ValueError
    entries = manifest["artifacts"]
    if (manifest["acceptance_id"] != source["acceptance_id"] or not _same(entries, source["evidence"])
            or len(imported) != len(entries)):
        raise ValueError
    for entry, item in zip(entries, imported):
        if not (item.sha256 == entry["sha256"] == reader.files.get("acceptance/" + entry["path"])
                and entry["facts_digest"] == item.document["metadata"]["veritrail_observation"]["facts_digest"]
                and entry["evidence_type"] == item.document["evidence_type"]):
            raise ValueError
    complete = len(observations) == len(declared) and all(row["execution_complete"] for row in observations.values())
    execution = "PLANNED" if not observations else "COMPLETED" if complete else "ERROR"
    replay = evaluate_acceptance(plan, imported, execution)
    if any(not _same(source.get(k), v) for k, v in replay.items()):
        reader.issue("EVIDENCE_DECISION_MISMATCH", _SOURCE, "用保存的证据复算，结果与原始报告不一致。",
                     "Replaying the saved evidence produced a different result from the original report.")


def _compare_rows(reader, contract, request, obligations, source, result):
    ids = [item["id"] for item in obligations]
    rows = source.get("rule_results")
    if not isinstance(rows, list):
        rows = []
    rules = {r.get("id"): r for r in rows if isinstance(r, dict) and isinstance(r.get("id"), str)}
    seen = Counter(r["id"] for r in rows if isinstance(r, dict) and isinstance(r.get("id"), str))
    invalid = len(rows) != len(rules)
    ledger, missing = [], []
    for item in obligations:
        name = _id("obligation-", item["id"])
        rule = rules.get(name, {}) if seen[name] == 1 else {}
        status = rule.get("status")
        if status not in ("PASS", "FAIL", "NOT_EVALUATED", "ERROR"):
            invalid = True
        if status not in ("PASS", "FAIL"):
            missing.append(item["id"])
        row = {k: item[k] for k in ("id", "kind", "statement", "method") if k in item}
        ledger.append({**row, "status": status, "rule_result": rule})
    if invalid or not _same(result.get("ledger"), ledger):
        reader.issue("RULE_MISMATCH", "result.json", "逐项结果有遗漏、重复，或与合同及原始报告不一致。",
                     "Check results are missing, duplicated or inconsistent with the contract and original report.")
    coverage = {"denominator": ids, "expected": len(ids), "evaluated": len(ids) - len(missing),
                "unresolved": missing, "complete": not missing}
    if not _same(result.get("coverage"), coverage):
        reader.issue("COVERAGE_MISMATCH", "result.json", "汇总的检查范围或数量与合同和逐项结果不一致。",
                     "The summary does not account for the checks required by the contract and their results.")
    if not invalid and "verdict" in source:
        complete = {check["id"]: rules.get(_id("complete-", check["id"]), {}).get("status") == "PASS"
                    for check in contract["checks"]}
        if not _same(result.get("method"), method_report(contract, ledger, source, complete)):
            reader.issue("METHOD_MISMATCH", "result.json", "实验或排查摘要与逐项结果不一致。",
                         "The experiment or diagnosis summary differs from the individual results.")
    return {"expected": len(ids), "passed": sum(row["status"] == "PASS" for row in ledger),
            "failed": sum(row["status"] == "FAIL" for row in ledger), "unknown": len(missing)}

def review_attempt(path: Path, task_id: str) -> dict:
    """Read one attempt. An intact failure or pending result is not a discrepancy."""
    path = Path(path)
    reader = _Reader(path)
    request, receipt = reader.read("request.json"), reader.read("receipt.json")
    source, result = reader.read(_SOURCE), reader.read("result.json")
    contract, selection = reader.read("contract.json"), reader.read("selection.json")
    saved, observations = reader.read(_PLAN), reader.read("observations.json")
    manifest, bundle = reader.read(_MANIFEST), reader.read(_BUNDLE)

    def read_code(document, field, allowed, name):
        code = document.get(field)
        if code in allowed:
            return code
        if not any(issue["file"] == name for issue in reader.issues):
            reader.issue("INVALID_STATUS", name, "缺少有效的验收结果或执行状态。",
                         "The record lacks a valid verdict or execution status.")
        return None

    records = [(source, _SOURCE), (result, "result.json"), (receipt, "receipt.json")]
    verdicts = [read_code(d, "verdict" if name == _SOURCE else "m_verdict",
                          ("PASS", "FAIL", "PENDING", "INCONCLUSIVE"), name) for d, name in records]
    executions = [read_code(d, "execution_status", ("PLANNED", "COMPLETED", "ERROR"), name)
                  for d, name in records]
    if len(set(verdicts) - {None}) > 1:
        v, r, s = [item or "?" for item in verdicts]
        reader.issue("VERDICT_MISMATCH", "result.json", f"验迹给出 {v}，验收程序记录为 {r}，收据写的是 {s}。",
                     f"Yanji reported {v}, the host recorded {r}, and the receipt says {s}.")
    if len(set(executions) - {None}) > 1:
        reader.issue("EXECUTION_MISMATCH", "result.json", "三份记录对检查的执行状态说法不一致。",
                     "The records disagree about the execution status.")
    review = {"attempt_id": path.name, "request": None, "plan_sha256": None, "source_verdict": verdicts[0],
              "received_verdict": verdicts[1], "execution_status": executions[0],
              "counts": dict.fromkeys(("expected", "passed", "failed", "unknown")), "issues": reader.issues}

    _inventory(reader, request, selection, receipt, bundle)
    if (request.get("task_id") != task_id or request.get("attempt_id") != path.name
            or not _same(receipt.get("request"), request)):
        reader.issue("REQUEST_MISMATCH", "request.json", "任务、检查轮次或收据里的请求对不上。",
                     "The task, attempt or request in the receipt does not match.")
    if not (sha256_json(contract) == request.get("contract_sha256") == receipt.get("contract_sha256")):
        reader.issue("CONTRACT_MISMATCH", "contract.json", "这份任务要求与检查请求或收据对不上。",
                     "The requirements do not match the request or receipt.")
    try:
        plan = make_plan(contract, request)
        obligations = contract["obligations"] + compiled_obligations(contract, request)
    except _ERRORS:
        reader.issue("INVALID_PLAN", "contract.json", "无法按这次请求和合同确定应有的检查项。",
                     "Cannot determine the required checks from this request and contract.")
        return review
    review["request"] = request
    if ("message_protocol" in receipt or "tool-sources/yanji/exchange.py" in reader.files
            or any(name.startswith("messages/") for name in reader.files)):
        from . import attempt_messages, exchange
        try:
            if receipt.get("message_protocol") != exchange.PROTOCOL:
                raise ValueError("Missing or unknown message protocol")
            attempt_messages.inputs(path, contract, request, observations, source=source)
        except _ERRORS:
            reader.issue("MESSAGE_MISMATCH", "messages", "本轮消息不全，或与原始记录对不上。",
                         "Some messages are missing or disagree with the original records.")
    review["includes_diagnosis"] = bool(contract.get("diagnoses"))
    review["plan_sha256"] = plan["seal"]["digest"]
    if (not _same(plan, saved) or not _same(plan, result.get("plan"))
            or source.get("acceptance_id") != _id("attempt-", path.name)
            or not _same(source.get("subject"), plan["subject"]) or not isinstance(source.get("plan"), dict)
            or source["plan"].get("sha256") != review["plan_sha256"]):
        reader.issue("PLAN_MISMATCH", _PLAN, "原始报告、程序版本或保存的检查规则与合同和请求不一致。",
                     "The saved report, program version or check plan differs from the contract and request.")
    try:
        review["counts"] = _compare_rows(reader, contract, request, obligations, source, result)
    except _ERRORS:
        reader.issue("INVALID_ROWS", "result.json", "无法可靠核对逐项检查结果。",
                     "Cannot reliably compare the individual check results.")
    try:
        _check_evidence(reader, observations, manifest, plan, request, source)
    except _ERRORS:
        reader.issue("EVIDENCE_MISMATCH", "observations.json", "原始观察与验迹使用的证据对不上或缺少记录。",
                     "The saved observations and the evidence used by Yanji disagree or are incomplete.")
    return review
