"""Process-locked task state with immutable contracts and chained history."""
from __future__ import annotations

from contextlib import contextmanager
import copy
from datetime import datetime, timezone
import errno
import json
import os
from pathlib import Path
import re
import threading
import time
import uuid

from veritrail.canonical import canonical_json_bytes, sha256_json
from yanji.artifacts import checked_path, paths_overlap, tree_identity


class StoreError(ValueError):
    pass


json_sha256 = sha256_json
_THREAD_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()
_HELD = threading.local()


def read_json(path: Path):
    return json.loads(checked_path(path).read_text(encoding="utf-8"))


def write_json(path: Path, value, *, replace: bool = False) -> None:
    path = checked_path(path, exists=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.parent / (".pending-" + uuid.uuid4().hex)
    raw = canonical_json_bytes(value) + b"\n"
    try:
        with temporary.open("xb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        if replace:
            checked_path(path, exists=False)
            os.replace(temporary, path)
        else:
            # An exclusive hard-link publication cannot overwrite an existing
            # contract/event, unlike POSIX rename. Remove only our temporary name.
            os.link(temporary, path)
            temporary.unlink()
        if os.name != "nt":
            directory_fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
    finally:
        if temporary.exists():
            temporary.unlink()


def _task_id(value: str) -> str:
    if not isinstance(value, str) or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", value) is None:
        raise StoreError("Task ID must be 1–64 letters, digits, underscores or hyphens")
    return value


class TaskStore:
    def __init__(self, root: Path):
        self.root = checked_path(root, exists=False)
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / ".locks").mkdir(exist_ok=True)
        checked_path(self.root / ".locks")

    def task_dir(self, task_id: str) -> Path:
        return checked_path(self.root / _task_id(task_id), exists=False)

    @contextmanager
    def locked(self, task_id: str, *, timeout: float = 30):
        path = checked_path(self.root / ".locks" / (_task_id(task_id) + ".lock"), exists=False)
        key = os.path.normcase(str(path))
        with _LOCKS_GUARD:
            thread_lock = _THREAD_LOCKS.setdefault(key, threading.RLock())
        if not thread_lock.acquire(timeout=timeout):
            raise TimeoutError("Task is busy in another local thread")
        depths = getattr(_HELD, "depths", {})
        _HELD.depths = depths
        if key in depths:
            depths[key] += 1
            try:
                yield
            finally:
                depths[key] -= 1
                thread_lock.release()
            return
        stream = None
        acquired = False
        try:
            stream = path.open("a+b")
            if stream.seek(0, os.SEEK_END) == 0:
                stream.write(b"\0"); stream.flush()
            deadline = time.monotonic() + timeout
            while True:
                stream.seek(0)
                try:
                    if os.name == "nt":
                        import msvcrt
                        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    acquired = True
                    break
                except OSError as exc:
                    if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                        raise
                    if time.monotonic() >= deadline:
                        raise TimeoutError("Task is busy in another process") from exc
                    time.sleep(0.02)
            depths[key] = 1
            yield
        finally:
            depths.pop(key, None)
            try:
                if acquired and stream is not None:
                    stream.seek(0)
                    if os.name == "nt":
                        import msvcrt
                        msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
            finally:
                if stream is not None:
                    stream.close()
                thread_lock.release()

    def _events(self, task_id: str) -> list[dict]:
        directory = checked_path(self.task_dir(task_id) / "events")
        result, previous = [], None
        for path in sorted(directory.glob("*.json")):
            value = read_json(path)
            sequence = len(result) + 1
            if (value.get("schema_version") != 1 or value.get("sequence") != sequence
                    or value.get("previous_sha256") != previous
                    or path.name != f"{sequence:08d}-{value.get('id')}.json"):
                raise StoreError("Task history is missing, reordered or inconsistent")
            result.append(value)
            previous = sha256_json(value)
        return result

    def _append(self, task_id: str, kind: str, data: dict) -> dict:
        events = self._events(task_id)
        event = {"schema_version": 1, "sequence": len(events) + 1, "id": uuid.uuid4().hex,
                 "previous_sha256": sha256_json(events[-1]) if events else None,
                 "kind": kind, "data": copy.deepcopy(data),
                 "created_at": datetime.now(timezone.utc).isoformat()}
        write_json(self.task_dir(task_id) / "events" / f"{event['sequence']:08d}-{event['id']}.json", event)
        return event

    def append_event(self, task_id: str, kind: str, data: dict) -> dict:
        if not isinstance(kind, str) or re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]{0,99}", kind) is None:
            raise StoreError("Invalid or reserved history event kind")
        return self._append(task_id, kind, data)

    def _validate(self, task_id: str, state: dict) -> None:
        if state.get("schema_version") != 1 or state.get("id") != task_id or type(state.get("revision")) is not int or state["revision"] < 1:
            raise StoreError("Malformed task state")
        contract = read_json(self.task_dir(task_id) / "contracts" / f"{state['revision']:04d}.json")
        if sha256_json(contract) != state.get("contract_sha256"):
            raise StoreError("Frozen contract bytes disagree with task state")
        attempts = state.get("attempts")
        if not isinstance(attempts, list) or any(not isinstance(value, str) for value in attempts) or len(set(attempts)) != len(attempts):
            raise StoreError("Malformed attempt history")
        if state.get("latest_attempt") != (attempts[-1] if attempts else None):
            raise StoreError("Latest attempt does not match append-only attempt history")
        for attempt in attempts:
            if not isinstance(attempt, str) or re.fullmatch(r"attempt-[0-9]{4,}-[0-9a-f]{8}", attempt) is None:
                raise StoreError("Invalid attempt identity")
            checked_path(self.task_dir(task_id) / "attempts" / attempt)
        if not isinstance(state.get("questions"), list) or not isinstance(state.get("answers"), list):
            raise StoreError("Questions and answers must be lists")
        if not isinstance(state.get("workspace"), str) or not Path(state["workspace"]).is_absolute():
            raise StoreError("Task workspace must be an absolute path")

    def _commit(self, task_id: str, state: dict) -> dict:
        self._validate(task_id, state)
        self._append(task_id, "_STATE_COMMITTED", {"state": state})
        write_json(self.task_dir(task_id) / "state.json", state, replace=True)
        return copy.deepcopy(state)

    def create(self, task_id: str, contract: dict, workspace: Path, *, revision_authority=None) -> dict:
        task_id = _task_id(task_id)
        workspace = checked_path(workspace)
        if paths_overlap(workspace, self.root):
            raise StoreError("Workspace and task storage must not contain one another")
        tree_identity(workspace)
        questions = contract.get("open_questions", [])
        if not isinstance(questions, list):
            raise StoreError("contract.open_questions must be a list")
        directory = self.task_dir(task_id)
        directory.mkdir()
        for name in ("contracts", "events", "attempts"):
            (directory / name).mkdir()
        write_json(directory / "contracts" / "0001.json", contract)
        state = {"schema_version": 1, "id": task_id, "revision": 1,
                 "contract_sha256": sha256_json(contract), "workspace": str(workspace),
                 "attempts": [], "latest_attempt": None, "status": "NEEDS_INPUT" if questions else "READY",
                 "questions": copy.deepcopy(questions), "answers": [],
                 "revision_authority": copy.deepcopy(revision_authority),
                 "original_contract_sha256": sha256_json(contract), "original_goal": contract.get("goal"),
                 "revision_history": [], "applied_revision_proposals": []}
        return self._commit(task_id, state)

    def load(self, task_id: str) -> dict:
        task_id = _task_id(task_id)
        states = [event["data"]["state"] for event in self._events(task_id) if event["kind"] == "_STATE_COMMITTED"]
        if not states:
            raise StoreError("Task creation has no committed state")
        projection_path = self.task_dir(task_id) / "state.json"
        if projection_path.exists():
            projection = read_json(projection_path)
            if sha256_json(projection) not in {sha256_json(value) for value in states}:
                raise StoreError("Mutable state projection does not match any committed history")
        latest = copy.deepcopy(states[-1])
        for state in states:
            self._validate(task_id, state)
        return latest

    def save(self, task_id: str, state: dict) -> dict:
        previous = self.load(task_id)
        for field in ("id", "revision", "contract_sha256", "workspace", "revision_authority",
                      "original_contract_sha256", "original_goal", "revision_history", "applied_revision_proposals"):
            if state.get(field) != previous.get(field):
                raise StoreError(f"Use the dedicated operation to change {field}")
        for field in ("attempts", "answers"):
            if state.get(field, [])[:len(previous[field])] != previous[field]:
                raise StoreError(f"Cannot erase existing {field}")
        return self._commit(task_id, state)

    def current_contract(self, task_id: str) -> dict:
        state = self.load(task_id)
        return read_json(self.task_dir(task_id) / "contracts" / f"{state['revision']:04d}.json")

    def revise(self, task_id: str, contract=None, *, proposal_id=None, authorization=None, key_path=None) -> dict:
        with self.locked(task_id):
            return self._revise_locked(task_id, contract, proposal_id=proposal_id,
                                       authorization=authorization, key_path=key_path)

    def _revise_locked(self, task_id: str, contract=None, *, proposal_id=None, authorization=None, key_path=None) -> dict:
        from .revision import RevisionError, validate_application
        if contract is not None or proposal_id is None or authorization is None or key_path is None:
            raise RevisionError("Direct revision is forbidden; propose exact changes and supply signed operator authorization")
        proposal, record = validate_application(self, task_id, proposal_id, authorization, key_path)
        contract = proposal["contract"]
        state = self.load(task_id)
        questions = contract.get("open_questions", [])
        if not isinstance(questions, list):
            raise StoreError("contract.open_questions must be a list")
        revisions = [int(path.stem) for path in (self.task_dir(task_id) / "contracts").glob("*.json") if path.stem.isdigit()]
        revision = max(revisions, default=0) + 1
        write_json(self.task_dir(task_id) / "contracts" / f"{revision:04d}.json", contract)
        selection = self.task_dir(task_id) / "authorities" / f"{revision:04d}" / "selection.json"
        write_json(selection, proposal["selection"])
        record["revision"] = revision
        write_json(self.task_dir(task_id) / "revision-records" / f"{revision:04d}.json", record)
        state.update(revision=revision, contract_sha256=sha256_json(contract),
                     status="NEEDS_INPUT" if questions else "READY", questions=copy.deepcopy(questions))
        state.setdefault("revision_history", []).append(record)
        state.setdefault("applied_revision_proposals", []).append(proposal_id)
        state.pop("delivery", None)
        return self._commit(task_id, state)

    def new_attempt(self, task_id: str) -> tuple[str, Path]:
        state = self.load(task_id)
        if state["questions"]:
            raise StoreError("Open questions must be resolved before starting an attempt")
        attempt = f"attempt-{len(state['attempts']) + 1:04d}-{uuid.uuid4().hex[:8]}"
        path = self.task_dir(task_id) / "attempts" / attempt
        path.mkdir()
        state["attempts"].append(attempt)
        state.update(latest_attempt=attempt, status="RUNNING")
        state.pop("delivery", None)
        self._commit(task_id, state)
        return attempt, path
