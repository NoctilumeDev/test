"""Read local history in both directions. Nothing here can approve or stop delivery."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re

from veritrail.canonical import sha256_json
from veritrail.errors import VeriTrailError
from veritrail.jsonio import read_stable_bytes

from .agent_review import review_agents
from .artifacts import checked_path
from .attempt_review import review_attempt
from .delivery_review import destination_names, review_delivery
from .reconciliation_text import render_reconciliation
from .store import _task_id


__all__ = ["load_record", "reconcile", "render_reconciliation"]
_ATTEMPT = re.compile(r"attempt-[0-9]{4,}-[0-9a-f]{8}")
_DELIVERY = re.compile(r"delivery-[0-9a-f]{32}")
_PROPOSAL = re.compile(r"proposal-[0-9a-f]{32}")
_EVENT = re.compile(r"[0-9]{8,}-[0-9a-f]{32}\.json")
_ERRORS = (OSError, ValueError, TypeError, KeyError, RecursionError, VeriTrailError)
_EXPORT = ("destination", "attempt_id", "contract_sha256", "candidate_sha256", "receipt_sha256")


def _now():
    return datetime.now(timezone.utc).isoformat()


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return obj


def load_record(path: Path):
    """Read a JSON value without following links or accepting ambiguous values."""
    try:
        raw = read_stable_bytes(checked_path(path), label="record", max_bytes=32 * 1024 * 1024)
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
        sha256_json(value)  # Reject non-finite numbers, overflow and invalid Unicode.
        return value
    except _ERRORS as exc:
        raise ValueError("Could not safely read this JSON record") from exc


def _same(a, b):
    return sha256_json(a) == sha256_json(b)


def _object(value):
    return value if isinstance(value, dict) else {}


def _matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value)


def _revision(value):
    return type(value) is int and value > 0


def _issue(code, file, zh, en):
    return {"code": code, "file": file, "zh": zh, "en": en}


class _History:
    def __init__(self, task):
        self.task = task
        self.findings = []
        self.progress = {"last_event_sequence": None, "last_event_at": None, "events_seen": 0}
        self.events = []
        self.by_kind = defaultdict(list)
        self.states = []
        self.before = {}
        self.revisions = {}
        self.started = {}
        self._read_events()

    def issue(self, *args):
        self.findings.append(_issue(*args))

    def read(self, relative):
        try:
            data = load_record(self.task / relative)
            if not isinstance(data, dict):
                raise ValueError
            return data
        except _ERRORS:
            self.issue("UNREADABLE_RECORD", relative, f"找不到或无法可靠读取 {relative}。",
                       f"Could not find or safely read {relative}.")
            return {}

    def entries(self, name, pattern, optional=False):
        try:
            directory = checked_path(self.task / name, exists=False)
            if optional and not directory.exists():
                return []
            items = sorted(p.name for p in directory.iterdir())
            if any(not pattern.fullmatch(item) for item in items):
                self.issue("UNEXPECTED_ENTRY", name, f"{name} 中有无法识别的文件或目录。",
                           f"Unexpected file or directory in {name}.")
            return [item for item in items if pattern.fullmatch(item)]
        except _ERRORS:
            self.issue("UNREADABLE_DIRECTORY", name, f"无法读取 {name} 目录。", f"Cannot read the {name} directory.")
            return []

    def _read_events(self):
        previous, ids, consecutive = None, set(), True
        self.event_names = self.entries("events", _EVENT)
        for index, name in enumerate(self.event_names, 1):
            file = f"events/{name}"
            event = self.read(file)
            seq, eid, created = (event.get(k) for k in ("sequence", "id", "created_at"))
            actual = (isinstance(eid, str) and eid not in ids and type(seq) is int and seq == index
                      and name == f"{index:08d}-{eid}.json" and _same(event.get("schema_version"), 1)
                      and "previous_sha256" in event and event["previous_sha256"] == previous
                      and isinstance(created, str) and isinstance(event.get("data"), dict)
                      and isinstance(event.get("kind"), str))
            if not actual:
                consecutive = False
                self.issue("EVENT_CHAIN_MISMATCH", file, "任务历史有缺失、重复、顺序错误或内容变动。",
                           "A task event is missing, repeated, out of order or changed.")
            if consecutive:
                self.progress.update(last_event_sequence=seq, last_event_at=created)
            previous = sha256_json(event)
            if not isinstance(event.get("data"), dict) or not isinstance(event.get("kind"), str):
                continue
            if isinstance(eid, str):
                ids.add(eid)
            self.before[id(event)] = self.states[-1] if self.states else {}
            self.events.append(event)
            self.by_kind[event["kind"]].append(event)
            if event["kind"] == "_STATE_COMMITTED":
                self._state(_object(event["data"].get("state")), file)
        self.progress["events_seen"] = len(self.events)
        self.latest = self.states[-1] if self.states else {}
        projection = self.read("state.json")
        if not self.states or not _same(projection, self.latest):
            self.issue("STATE_MISMATCH", "state.json", "当前任务记录与历史中最后一次保存的状态对不上。",
                       "The current task record differs from the last saved state.")

    def _state(self, state, file):
        prev = self.states[-1] if self.states else {}
        self.states.append(state)
        attempts, rev = state.get("attempts"), state.get("revision")
        if (state.get("id") != self.task.name or not _same(state.get("schema_version"), 1)
                or not _revision(rev) or not isinstance(attempts, list)
                or any(not _matches(_ATTEMPT, a) for a in attempts) or len(set(attempts)) != len(attempts)
                or state.get("latest_attempt") != (attempts[-1] if attempts else None)
                or not isinstance(state.get("deliveries", []), list)):
            self.issue("INVALID_STATE", file, "任务编号、合同版本或检查清单有问题。",
                       "The task ID, contract revision or check history is invalid.")
            return
        prior = prev.get("attempts")
        if isinstance(prior, list) and (attempts[:len(prior)] != prior or len(attempts) > len(prior) + 1):
            self.issue("ATTEMPT_HISTORY_MISMATCH", file, "历史中的验收次数或顺序被改动。", "The check history changed order or length.")
        for item in attempts:
            self.started.setdefault(item, state)
        first = self.revisions.setdefault(rev, state)
        if (first.get("contract_sha256") != state.get("contract_sha256")
                or (_revision(prev.get("revision")) and rev < prev["revision"])
                or any(not _same(state.get(k), self.states[0].get(k))
                       for k in ("original_contract_sha256", "revision_authority", "workspace"))):
            self.issue("STATE_VERSION_MISMATCH", file, "同一任务的合同、工具环境或权限记录前后不符。",
                       "The contract, workspace or authority changed inconsistently in task history.")
        old, new = prev.get("deliveries", []), state.get("deliveries", [])
        if ((isinstance(old, list) and not _same(new[:len(old)], old))
                or (state.get("status") == "DELIVERED" and (not new or not _same(new[-1], state.get("delivery"))))):
            self.issue("DELIVERY_HISTORY_MISMATCH", file, "历史中的交付记录前后不符。",
                       "Saved states disagree about the exports.")

    def index(self, kinds, key, pattern):
        index = defaultdict(list)
        for kind in kinds:
            for event in self.by_kind[kind]:
                name = event["data"].get(key)
                if _matches(pattern, name):
                    index[name].append(event)
                else:
                    self.issue("INVALID_EVENT_ID", "events", f"{kind} 记录没有有效的 {key}。",
                               f"A {kind} event has no valid {key}.")
        return index

    def contracts(self):
        revisions = {f"{rev:04d}" for rev in self.revisions}
        files = self.entries("contracts", re.compile(r"[0-9]{4,}\.json"))
        tools = self.entries("authorities", re.compile(r"[0-9]{4,}"))
        records = self.entries("revision-records", re.compile(r"[0-9]{4,}\.json"), optional=True)
        if ({f[:-5] for f in files} != revisions or set(tools) != revisions
                or {f[:-5] for f in records} != revisions - {"0001"}):
            self.issue("REVISION_INVENTORY", "contracts", "保存的合同、检查工具或修订记录与任务历史对不上。",
                       "Saved contracts, tools or revisions do not match task history.")
        selections = {}
        for rev, state in self.revisions.items():
            name = f"contracts/{rev:04d}.json"
            contract = self.read(name)
            if (not contract or sha256_json(contract) != state.get("contract_sha256")
                    or (rev == 1 and "original_contract_sha256" in state
                        and state["original_contract_sha256"] != state.get("contract_sha256"))):
                self.issue("CONTRACT_MISMATCH", name, "合同与当时确认的版本不同或无法读取。",
                           "The contract differs from the saved revision or cannot be read.")
            selection = f"authorities/{rev:04d}/selection.json"
            value = self.read(selection)
            identity = _object(value.get("identity"))
            if (not identity or sha256_json(identity) != value.get("sha256")
                    or not _same(identity.get("authorities"), value.get("authorities"))):
                self.issue("SELECTION_MISMATCH", selection, "检查工具与保存的版本对不上。",
                           "The verification tools do not match the saved version.")
            selections[rev] = value.get("sha256")
        self._changes()
        return selections

    def _changes(self):
        proposed = self.index(["REVISION_PROPOSED"], "proposal_id", _PROPOSAL)
        approved = self.index(["REVISION_AUTHORIZED"], "proposal_id", _PROPOSAL)
        ids = self.entries("revision-proposals", _PROPOSAL, optional=True)
        proposals = {}
        for name in dict.fromkeys([*ids, *proposed, *approved]):
            file = f"revision-proposals/{name}/proposal.json"
            value = proposals[name] = self.read(file)
            digest = value.get("proposal_sha256")
            if (len(proposed[name]) != 1 or proposed[name][0]["data"].get("proposal_sha256") != digest
                    or value.get("task_id") != self.task.name or value.get("proposal_id") != name
                    or sha256_json({k: v for k, v in value.items() if k != "proposal_sha256"}) != digest
                    or sha256_json(value.get("contract")) != value.get("contract_sha256")
                    or sha256_json(value.get("base_contract")) != value.get("base_contract_sha256")):
                self.issue("PROPOSAL_MISMATCH", file, "合同修改申请与任务历史不符。",
                           "The proposed change disagrees with task history.")
        changes = []
        for rev, state in self.revisions.items():
            if rev == 1:
                continue
            file = f"revision-records/{rev:04d}.json"
            record = self.read(file)
            changes.append(record)
            proposal_id = record.get("proposal_id")
            auth = _object(record.get("authorization"))
            if (not _matches(_PROPOSAL, proposal_id) or proposal_id not in proposals
                    or len(approved[proposal_id]) != 1 or approved[proposal_id][0]["data"].get("revision") != rev
                    or approved[proposal_id][0]["data"].get("contract_sha256") != state.get("contract_sha256")
                    or record.get("revision") != rev or not auth or auth.get("task_id") != self.task.name
                    or record.get("contract_sha256") != state.get("contract_sha256")
                    or sha256_json(auth) != record.get("authorization_sha256")
                    or any(record.get(k) != proposals[proposal_id].get(k)
                           for k in ("base_contract_sha256", "contract_sha256", "proposal_sha256"))
                    or any(record.get(k) != auth.get(k) for k in ("proposal_id", "proposal_sha256", "signer_fingerprint"))
                    or not _same(state.get("revision_history"), changes)):
                self.issue("REVISION_MISMATCH", file, "合同修订和对应的授权记录对不上。",
                           "The contract revision and approval records do not agree.")
        if (len(changes) != len(approved) or not _same(self.latest.get("revision_history", []), changes)
                or not _same(self.latest.get("applied_revision_proposals", []), [c.get("proposal_id") for c in changes])):
            self.issue("REVISION_HISTORY_MISMATCH", "events", "修订清单与历史中的授权记录不符。",
                       "The revision list differs from the recorded approvals.")


def _attempts(history, tools):
    names = history.entries("attempts", _ATTEMPT)
    endings = history.index(["VERIFIED", "ATTEMPT_INTERRUPTED"], "attempt_id", _ATTEMPT)
    rows = {}
    for name in dict.fromkeys([*history.started, *endings, *names]):
        row = rows[name] = review_attempt(history.task / "attempts" / name, history.task.name)
        issues = row["issues"]
        state = history.started.get(name, {})
        request = row.get("request") or {}
        if (not state or state.get("latest_attempt") != name or state.get("status") != "RUNNING"
                or request.get("contract_sha256") != state.get("contract_sha256")
                or request.get("tools_sha256") != tools.get(state.get("revision"))):
            issues.append(_issue("ATTEMPT_HISTORY_MISMATCH", "request.json", "这轮验收与开始时的任务、合同或检查工具对不上。",
                                 "This check disagrees with the task, contract or tools recorded at its start."))
        if len(endings[name]) != 1:
            issues.append(_issue("ATTEMPT_END_COUNT", "", "缺少这轮验收的结束记录，或有多条结束记录。",
                                 "This check has no closing event or more than one."))
            continue
        event = endings[name][0]
        data, previous = event["data"], history.before[id(event)]
        if event["kind"] == "ATTEMPT_INTERRUPTED":
            issues.append(_issue("ATTEMPT_INTERRUPTED", "", "这次验收中断了。", "Verification stopped early."))
        elif (data.get("m_verdict") != row["received_verdict"] or type(data.get("delivery_eligible")) is not bool
              or previous.get("latest_attempt") != name
              or previous.get("status") != ("PASSED" if data["delivery_eligible"] else
                                            "NEEDS_REPAIR" if data.get("m_verdict") == "FAIL" else "PENDING")
              or (data["delivery_eligible"] and (row["received_verdict"] != "PASS" or row["execution_status"] != "COMPLETED"))):
            issues.append(_issue("ATTEMPT_EVENT_MISMATCH", "result.json", "任务历史里的验收结果与这轮记录不符。",
                                 "The saved result and the task history disagree about this check."))
    return rows


def _deliveries(history, attempts, destinations):
    starts = history.index(["DELIVERY_REQUESTED"], "delivery_id", _DELIVERY)
    ends = history.index(["DELIVERY_FINISHED"], "delivery_id", _DELIVERY)
    names = history.entries("deliveries", _DELIVERY, optional=True)
    exports = [event["data"] for event in history.by_kind["DELIVERY_EXPORTED"]]
    if not _same(history.latest.get("deliveries", []), exports):
        history.issue("EXPORT_HISTORY_MISMATCH", "state.json", "任务中的交付清单与实际导出记录对不上。",
                      "The task's delivery list and the export events disagree.")
    positions = {id(event): i for i, event in enumerate(history.events)}
    matched, rows = set(), []
    for name in dict.fromkeys([*starts, *ends, *names]):
        start = starts[name][0] if len(starts[name]) == 1 else None
        end = ends[name][0] if len(ends[name]) == 1 else None
        row = review_delivery(history.task / "deliveries" / name, history.task.name, attempts,
                              start and start["data"], end and end["data"], destinations)
        rows.append(row)
        issues = row["issues"]
        if len(starts[name]) > 1 or len(ends[name]) > 1 or (start and end and positions[id(start)] >= positions[id(end)]):
            issues.append(_issue("DELIVERY_EVENT_ORDER", "", "同一次交付的开始或结束记录重复，或顺序不对。",
                                 "Delivery events are duplicated or out of order."))
        if start:
            state = history.before[id(start)]
            if (state.get("latest_attempt") != row["attempt_id"] or state.get("revision") != row["contract_revision"]
                    or state.get("contract_sha256") != row["contract_sha256"]):
                issues.append(_issue("DELIVERY_STATE_MISMATCH", "request.json", "交付用的验收记录或合同与当时的任务版本不同。",
                                     "The check or contract does not match the task at delivery time."))
        exported = [e for e in history.by_kind["DELIVERY_EXPORTED"]
                    if _same(e["data"], {k: row.get(k) for k in _EXPORT})]
        if exported or row["status"] == "DELIVERED":
            if (len(exported) != 1 or not row["published"] or id(exported[0]) in matched
                    or (start and positions[id(exported[0])] < positions[id(start)])
                    or (end and positions[id(exported[0])] > positions[id(end)])):
                issues.append(_issue("DELIVERY_EXPORT_MISMATCH", "outcome.json", "这次交付与任务历史里的导出记录对不上。",
                                     "This delivery disagrees with the export events in task history."))
            matched.update(map(id, exported))
    # Early hosts saved only an export event. Do not invent a delivery ID or
    # treat the receipt's PASS as the missing source and receiver records.
    unmatched = [e["data"] for e in history.by_kind["DELIVERY_EXPORTED"] if id(e) not in matched]
    for record in unmatched:
        history.issue("UNTRACED_EXPORT", "events", "有一次导出缺少对应的逐次交付记录，无法核对两端收到的结果。",
                      "One export lacks a matching delivery record. The two verdicts cannot be compared.")
    known = {os.path.normcase(r[key]) for r in rows for key in ("destination", "staging") if r.get(key)}
    for target in destinations:
        if known.isdisjoint(destination_names(target)):
            history.issue("UNMATCHED_DESTINATION", "deliveries", "指定的目录与已记录的交付位置对不上，未读取该目录。",
                          "A selected directory matches no recorded delivery and was not read.")
    return rows, [{k: item.get(k) for k in _EXPORT} for item in unmatched]


def reconcile(root: Path, task_id: str, destinations=()) -> dict:
    """Compare the local task records. No lock, update, agent or external checker runs."""
    task = checked_path(Path(root) / _task_id(task_id))
    if not task.is_dir() or task.name != task_id or not any(task.iterdir()):
        raise ValueError("Task records not found")
    history = _History(task)
    attempts = _attempts(history, history.contracts())
    deliveries, unmatched = _deliveries(history, attempts, tuple(destinations or ()))
    agents = review_agents(task, history.events)
    for rows, key, folder in ((attempts.values(), "attempt_id", "attempts"),
                              (deliveries, "delivery_id", "deliveries"), (agents, "agent_id", None)):
        for row in rows:
            for issue in row["issues"]:
                file = issue["file"]
                if folder:
                    file = f"{folder}/{row[key]}/{file}".rstrip("/")
                history.findings.append({**issue, "file": file, key: row[key]})
    if history.entries("events", _EVENT) != history.event_names:
        history.issue("HISTORY_CHANGED", "events", "核对期间任务历史有更新。请重新核对。",
                      "Task history changed during this review. Run it again.")
    history.progress["last_read_at"] = _now()
    return {
        "schema_version": "yanji-reconciliation/1", "task_id": task_id, "generated_at": _now(),
        "scope": "local-task-history", "progress": history.progress,
        "state": {k: history.latest.get(k) for k in ("status", "revision", "latest_attempt", "contract_sha256")},
        "attempts": list(attempts.values()), "deliveries": deliveries, "unmatched_exports": unmatched,
        "agent_runs": agents, "findings": history.findings,
        "limits": ["local-records-only", "explicit-delivery-paths-only", "same-account", "no-authorization-decision"],
    }
