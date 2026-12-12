"""Compare the local agent command records with the task history.

An agent reply describes what the agent claims. Even a consistent local process
record does not prove tool use inside the agent, cloud execution or approval.
"""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path, PurePosixPath
import re

from veritrail.canonical import sha256_bytes, sha256_json
from veritrail.errors import VeriTrailError
from veritrail.jsonio import load_json_object_bytes, read_stable_bytes

from . import agents, exchange
from .artifacts import checked_path

_AGENT = re.compile(r"agent-[0-9a-f]{32}")
_ERRORS = (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError, VeriTrailError)
_LIMIT = 32 * 1024 * 1024


def _object(value):
    return value if isinstance(value, dict) else {}


def _parts(value):
    # Archived paths are labels only. Moving a task folder between machines
    # must never cause the reviewer to open files at the original location.
    if not isinstance(value, str) or not value or "\x00" in value:
        return ()
    parts = PurePosixPath(value.replace("\\", "/")).parts
    return () if ".." in parts else parts


def _same(left, right):
    try:
        return sha256_json(left) == sha256_json(right)
    except _ERRORS:
        return False


def _issue(code, file, zh, en):
    return {"code": "AGENT_" + code, "file": file, "zh": zh, "en": en}


def _row(agent_id):
    return {"agent_id": agent_id, "action": None, "event_action": None, "process_status": None,
            "revision": None, "issues": []}


class _Reader:
    def __init__(self, root, row):
        self.root = root
        self.base = "agent-runs/" + row["agent_id"] + "/"
        self.issues = row["issues"]

    def issue(self, code, name, zh, en):
        self.issues.append(_issue(code, self.base + name, zh, en))

    def read(self, name, *, local=True, log=False):
        relative = self.base + name if local else name
        try:
            path = checked_path(self.root / relative, exists=False)
            if not path.is_relative_to(self.root):
                raise ValueError
            if not path.exists():
                self.issues.append(_issue("MISSING_FILE", relative, f"缺少 {name}。", f"Missing {name}."))
                return None
            limit = 4 * 1024 * 1024 if name == "response.json" else _LIMIT
            raw = read_stable_bytes(path, label=name, max_bytes=limit)
            if log:
                return raw
            value = load_json_object_bytes(raw, label=name, name=name)
            sha256_json(value)
            return value
        except _ERRORS:
            self.issues.append(_issue("UNREADABLE_FILE", relative, f"无法可靠读取 {name}。",
                                      f"Could not safely read {name}."))
            return None


def _request(reader, row, state, request, stdin):
    if request is None:
        return
    if stdin is not None and not _same(request, stdin):
        reader.issue("STDIN_MISMATCH", "process/stdin.json", "命令收到的输入和任务请求不一致。",
                     "The command input differs from the work request.")
    if not state:
        reader.issue("MISSING_STATE", "request.json", "找不到这次回复之前的任务版本。",
                     "No task revision was recorded before this reply.")
        return
    revision = state.get("revision")
    if (type(revision) is not int or revision <= 0 or type(request.get("revision")) is not int
            or request["revision"] != revision or state.get("id") != reader.root.name
            or request.get("task_id") != reader.root.name or not isinstance(state.get("workspace"), str)
            or request.get("workspace") != state["workspace"]
            or any(not _same(request.get(k), state.get(k)) for k in ("answers", "questions", "original_contract_sha256"))):
        reader.issue("REQUEST_MISMATCH", "request.json", "请求中的任务、版本、工作目录或问答记录与当时的任务不符。",
                     "The work request differs from the task, revision, workspace or answers recorded at the time.")
    if type(revision) is int and revision > 0:
        row["revision"] = revision
        contract = reader.read(f"contracts/{revision:04d}.json", local=False)
        if contract is not None and (not _same(contract, request.get("contract"))
                                     or sha256_json(contract) != state.get("contract_sha256")):
            reader.issue("CONTRACT_MISMATCH", "request.json", "这次请求使用的要求和当时登记的版本对不上。",
                         "The request used different requirements from those recorded for that revision.")
    # A first request has no previous check. Stale checks may also lack feedback.
    feedback = _object(request.get("feedback"))
    if "request" in feedback:
        previous = state.get("latest_attempt")
        if (not isinstance(previous, str) or not re.fullmatch(r"attempt-[0-9]{4,}-[0-9a-f]{8}", previous)
                or not _same(feedback["request"], reader.read(f"attempts/{previous}/request.json", local=False))):
            reader.issue("FEEDBACK_MISMATCH", "request.json", "请求中的反馈与之前那轮检查对不上。",
                         "The feedback in this request does not match the previous check.")


def _action(reply):
    action = reply.get("action")
    if action == "candidate" and set(reply) == {"action"}:
        return action
    if action == "ask" and set(reply) == {"action", "questions"}:
        questions = reply["questions"]
        if isinstance(questions, list) and questions and all(isinstance(v, str) and v.strip() for v in questions):
            return action
    if action == "blocked" and set(reply) == {"action", "reason"}:
        if isinstance(reply["reason"], str) and reply["reason"].strip():
            return action
    return None


def _process(reader, row, process, request, event):
    for stream in ("stdout", "stderr"):
        name = f"process/{stream}.log"
        raw = reader.read(name, log=True)
        if raw is None or process is None:
            continue
        info = _object(process.get(stream))
        expected = (reader.root.name, "agent-runs", row["agent_id"], "process", stream + ".log")
        if (info.get("sha256") != sha256_bytes(raw) or type(info.get("bytes")) is not int
                or info["bytes"] != len(raw) or info.get("preview") != raw[:2048].decode("utf-8", errors="replace")
                or _parts(info.get("path"))[-5:] != expected):
            reader.issue("OUTPUT_MISMATCH", name, f"{stream}.log 和命令记录对不上。",
                         f"{stream}.log does not match the command record.")
    if process is None:
        return
    if event is not None and not _same(process, _object(event.get("response")).get("process")):
        reader.issue("PROCESS_MISMATCH", "process/process.json", "任务历史和本地文件中的命令记录不一致。",
                     "The command record differs from the copy in the task history.")
    status = process.get("status")
    if status in ("COMPLETED", "TIMEOUT", "ERROR", "ABORTED"):
        row["process_status"] = status
    argv = process.get("argv")
    if (row["process_status"] is None or not isinstance(argv, list) or not argv
            or not all(isinstance(s, str) and "\x00" not in s for s in argv) or not argv[0]
            or not isinstance(process.get("cwd"), str)
            or (request is not None and request.get("workspace") != process["cwd"])
            or (status == "COMPLETED" and (type(process.get("returncode")) is not int
                or process["returncode"] != 0 or _object(process.get("cleanup")).get("complete") is not True))):
        reader.issue("INVALID_PROCESS", "process/process.json", "命令、工作目录或退出记录不完整或相互矛盾。",
                     "The command, workspace or exit records are incomplete or inconsistent.")


def _messages(reader, agent_id, saved, assignment, response):
    """Read claims from the retained pair only after matching it to the recorded run."""
    try:
        exchange.validate(assignment, event="assignment")
        if (assignment["run_id"] != agent_id or assignment["version"] is not None or assignment["missing"]
                or assignment["task_id"] != reader.root.name or saved.get("protocol") != exchange.PROTOCOL
                or saved.get("request_sha256") != assignment["sha256"]):
            raise ValueError
        agents.verify_command_input(reader.root / reader.base, assignment)
    except _ERRORS:
        reader.issue("MESSAGE_REQUEST", "request.json", "任务消息和这次调用的记录对不上。",
                     "The assignment does not match this agent call.")
        return None, None
    order = assignment["data"]["order"]
    if response is None:
        return order, None  # The reader already identified the missing or unreadable file.
    try:
        data = agents.agent_reply(assignment, response)
        if saved.get("response_sha256") != response["sha256"]:
            raise ValueError
        return order, data
    except _ERRORS:
        reader.issue("MESSAGE_REPLY", "response.json", "回复和这次任务的请求或原回复记录对不上。",
                     "The reply does not match this assignment or the originally recorded reply.")
        return order, None


def _review(root, agent_id, matches):
    row = _row(agent_id)
    reader = _Reader(root, row)
    if len(matches) != 1:
        row["issues"].append(_issue("EVENT_COUNT", "events", f"应有 1 条回复记录，实际找到 {len(matches)} 条。",
                                    f"Expected one reply event, found {len(matches)}."))
    event, state = matches[0] if len(matches) == 1 else (None, None)
    reply = _object(_object(event).get("response"))
    recorded = {k: v for k, v in reply.items() if k not in ("process", "message")}
    event_action = _action(recorded)
    row["event_action"] = event_action
    try:
        directory = checked_path(root / "agent-runs" / agent_id)
        if not directory.is_dir() or directory.parent != root / "agent-runs":
            raise ValueError
    except _ERRORS:
        reader.issue("MISSING_DIRECTORY", "", "本地回复目录缺失或无法安全读取。",
                     "The local reply folder is missing or unsafe to read.")
        return row
    request = reader.read("request.json")
    stdin = reader.read("process/stdin.json")
    actual = reader.read("response.json")
    if "message" in reply or any(_object(doc).get("schema_version") == exchange.PROTOCOL
                                 for doc in (request, stdin, actual)):
        request, actual = _messages(reader, agent_id, _object(reply.get("message")), request, actual)
        # Compare the unwrapped order to the original task only after checking both exact inputs.
        stdin = None
    _request(reader, row, state, request, stdin)
    process = reader.read("process/process.json")
    _process(reader, row, process, request, event)
    if actual is not None:
        row["action"] = _action(actual)
        if row["action"] is None:
            reader.issue("INVALID_REPLY", "response.json", "助手回复的格式不符合约定。",
                         "The agent reply does not follow the agreed format.")
    if event is not None:
        # The host reports a blocked command on failure, even if a partial reply exists.
        if (event_action is None or (row["process_status"] == "COMPLETED" and actual is not None
                                     and not _same(recorded, actual))
                or (row["process_status"] in ("ERROR", "TIMEOUT", "ABORTED") and event_action != "blocked")):
            reader.issue("REPLY_MISMATCH", "response.json", "任务历史中的回复与回复文件或命令状态不符。",
                         "The reply in the history disagrees with the reply file or command status.")
    return row


def review_agents(task_dir: Path, events: list[dict]) -> list[dict]:
    """Review each local reply once. Supply the task's ordered history, including states."""
    rows, by_id = [], defaultdict(list)
    state = None
    for event in events:
        data = _object(_object(event).get("data"))
        if _object(event).get("kind") == "_STATE_COMMITTED":
            state = _object(data.get("state"))
        elif _object(event).get("kind") == "AGENT_RESPONSE":
            parts = _parts(data.get("directory"))
            if parts[-3:-1] != (task_dir.name, "agent-runs") or not _AGENT.fullmatch(parts[-1]):
                row = _row("unknown")
                row["issues"].append(_issue("INVALID_EVENT", "events", "回复记录没有指向本任务的有效目录。",
                                            "The reply event does not identify a valid folder for this task."))
                rows.append(row)
                continue
            by_id[parts[-1]].append((data, state))
    try:
        root = checked_path(task_dir)
        folder = checked_path(root / "agent-runs", exists=False)
        if not root.is_dir() or folder.parent != root:
            raise ValueError
        if folder.exists():
            for child in sorted(folder.iterdir()):
                if _AGENT.fullmatch(child.name):
                    by_id.setdefault(child.name, [])
                else:
                    row = _row("unknown")
                    row["issues"].append(_issue("UNEXPECTED_ENTRY", "agent-runs", "发现未登记的文件或目录。",
                                                "Unexpected file or folder in the agent records."))
                    rows.append(row)
    except _ERRORS:
        row = _row("unknown")
        row["issues"].append(_issue("UNREADABLE_DIRECTORY", "agent-runs", "无法安全读取本地助手记录目录。",
                                    "The local agent records folder could not be read safely."))
        return rows + [row]
    return rows + [_review(root, agent_id, matches) for agent_id, matches in by_id.items()]
