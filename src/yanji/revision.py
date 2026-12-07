"""Explicit, single-use operator authorization for exact contract/tool revisions.

HMAC keys belong outside candidate, verifier packs, task storage and repositories.
This is not a boundary against a process that can read the operator's key or
rewrite the trusted host under the same OS account.
"""
from __future__ import annotations

import copy
import hashlib
import hmac
import os
from pathlib import Path
import re
import secrets
import stat
import time
import uuid

from veritrail.canonical import canonical_json_bytes, sha256_json
from .artifacts import checked_path, paths_overlap


class RevisionError(ValueError):
    pass


def _ttl(value: int) -> int:
    if type(value) is not int or not 1 <= value <= 86400:
        raise RevisionError("Authorization lifetime must be 1..86400 seconds")
    return value


def _external_key_path(path: Path, forbidden_roots=(), *, exists=True) -> Path:
    path = checked_path(Path(path), exists=exists)
    if any(paths_overlap(path, Path(root)) for root in forbidden_roots):
        raise RevisionError("Operator key must be outside candidate, verification packs and task storage")
    if any((parent / ".git").exists() for parent in path.parents):
        raise RevisionError("Operator key must not be stored in a repository")
    return path


def _key_bytes(path: Path, forbidden_roots=()) -> bytes:
    path = _external_key_path(path, forbidden_roots)
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise RevisionError("Operator key must be an ordinary, non-hardlinked file")
    key = path.read_bytes()
    if len(key) != 32:
        raise RevisionError("Operator HMAC key must contain exactly 32 random bytes")
    return key


def create_operator_key(path: Path) -> dict:
    path = _external_key_path(path, exists=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    key = secrets.token_bytes(32)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(key)
        stream.flush()
        os.fsync(stream.fileno())
    return {"path": str(path), "fingerprint": hashlib.sha256(key).hexdigest()}


def bind_authority(key_path: Path, forbidden_roots=()) -> dict:
    key = _key_bytes(key_path, forbidden_roots)
    return {"scheme": "hmac-sha256", "fingerprint": hashlib.sha256(key).hexdigest(),
            "task_nonce": uuid.uuid4().hex}


def proposal_directory(store, task_id: str, proposal_id: str) -> Path:
    if not isinstance(proposal_id, str) or re.fullmatch(r"proposal-[0-9a-f]{32}", proposal_id) is None:
        raise RevisionError("A frozen revision proposal ID is required; direct contract revision is forbidden")
    return store.task_dir(task_id) / "revision-proposals" / proposal_id


def authority_view(selection: dict | None) -> dict | None:
    """Compare tool bytes/specifications without mistaking a new copy path for a new tool."""
    if selection is None:
        return None
    view = copy.deepcopy(selection["identity"])
    for frozen in view["authorities"].values():
        if frozen["kind"] != "command":
            continue
        root = Path(frozen["pack"]["root"])
        executable = Path(frozen["executable"]["path"])
        if executable.is_relative_to(root):
            frozen["executable"]["path"] = "{pack}/" + executable.relative_to(root).as_posix()
        frozen["pack"].pop("root")
        frozen.pop("sha256")
    return view


def changes_between(before: dict, after: dict, old_selection: dict | None, selection: dict) -> list[dict]:
    changes = []

    def add(path, action, old, new):
        change = {"path": path, "required_action": action, "before": old, "after": new}
        changes.append({"change_id": "change-" + sha256_json(change), **change})

    for field in sorted(set(before) | set(after)):
        if sha256_json(before.get(field)) == sha256_json(after.get(field)):
            continue
        if field in {"checks", "obligations"}:
            old_items = {item["id"]: item for item in before.get(field, [])}
            new_items = {item["id"]: item for item in after.get(field, [])}
            for item_id in sorted(set(old_items) | set(new_items)):
                old, new = old_items.get(item_id), new_items.get(item_id)
                if sha256_json(old) == sha256_json(new):
                    continue
                action = "retire" if new is None else "add" if old is None else "replace"
                if field == "checks":
                    action = "change_authority"
                add(f"/{field}/{item_id}", action, old, new)
            # Array order is also an exact change, including execution order.
            if list(old_items) != list(new_items):
                add(f"/{field}/@order", "replace", list(old_items), list(new_items))
        else:
            action = ("change_scope" if field in {"goal", "scope", "assumptions", "exclusions"}
                      else "advance_version" if field == "version" else "replace")
            add("/" + field, action, before.get(field), after.get(field))
    old_tools, new_tools = authority_view(old_selection), authority_view(selection)
    if sha256_json(old_tools) != sha256_json(new_tools):
        add("/authority_selection", "change_authority", old_tools, new_tools)
    return changes


def make_proposal(task_id, state, before, after, old_selection, selection, proposal_id, ttl_seconds=3600) -> dict:
    authority = state.get("revision_authority")
    if not authority:
        raise RevisionError("Legacy task has no frozen operator authority; direct revision is forbidden")
    if before["id"] != after["id"] or after["version"] <= before["version"]:
        raise RevisionError("Revision must keep contract id and increase version")
    now = int(time.time())
    proposal = {"schema_version": 1, "proposal_id": proposal_id, "task_id": task_id,
                "task_nonce": authority["task_nonce"], "signer_fingerprint": authority["fingerprint"],
                "base_revision": state["revision"], "base_contract": before,
                "base_contract_sha256": state["contract_sha256"], "contract": after,
                "contract_sha256": sha256_json(after), "base_selection": old_selection,
                "selection": selection, "selection_sha256": sha256_json(selection),
                "changes": changes_between(before, after, old_selection, selection),
                "created_at": now, "expires_at": now + _ttl(ttl_seconds)}
    proposal["proposal_sha256"] = sha256_json(proposal)
    return proposal


def _check_proposal(proposal: dict) -> None:
    expected = {"schema_version", "proposal_id", "task_id", "task_nonce", "signer_fingerprint",
                "base_revision", "base_contract", "base_contract_sha256", "contract", "contract_sha256",
                "base_selection", "selection", "selection_sha256", "changes", "created_at", "expires_at",
                "proposal_sha256"}
    if not isinstance(proposal, dict) or set(proposal) != expected or proposal["schema_version"] != 1:
        raise RevisionError("Malformed revision proposal")
    if sha256_json({k: v for k, v in proposal.items() if k != "proposal_sha256"}) != proposal["proposal_sha256"]:
        raise RevisionError("Proposal changed after freezing")
    for value, digest in (("base_contract", "base_contract_sha256"), ("contract", "contract_sha256"),
                          ("selection", "selection_sha256")):
        if sha256_json(proposal[value]) != proposal[digest]:
            raise RevisionError("Proposal binding mismatch: " + value)
    if sha256_json(proposal["changes"]) != sha256_json(changes_between(proposal["base_contract"], proposal["contract"],
                                                                     proposal["base_selection"], proposal["selection"])):
        raise RevisionError("Proposal does not enumerate its exact changes")
    if (type(proposal["created_at"]) is not int or type(proposal["expires_at"]) is not int
            or not 0 < proposal["expires_at"] - proposal["created_at"] <= 86400):
        raise RevisionError("Malformed proposal lifetime")
    if int(time.time()) < proposal["created_at"] or int(time.time()) >= proposal["expires_at"]:
        raise RevisionError("Proposal expired or is not yet valid")


def _decisions(proposal, decisions):
    expected = {item["change_id"]: item["required_action"] for item in proposal["changes"]}
    if (not isinstance(decisions, list) or len(decisions) != len(expected)
            or any(not isinstance(item, dict) or set(item) != {"change_id", "action", "reason"}
                   or not isinstance(item["change_id"], str) or item["change_id"] not in expected
                   or item["action"] != expected[item["change_id"]]
                   or not isinstance(item["reason"], str) or not item["reason"].strip() for item in decisions)
            or len({item["change_id"] for item in decisions}) != len(expected)):
        raise RevisionError("Operator must explicitly authorize each exact change and its required action")
    return sorted(copy.deepcopy(decisions), key=lambda d: d["change_id"])


def authorize(proposal: dict, key_path: Path, decisions: list, ttl_seconds=900) -> dict:
    _check_proposal(proposal)
    key = _key_bytes(key_path)
    if hashlib.sha256(key).hexdigest() != proposal["signer_fingerprint"]:
        raise RevisionError("Operator key does not match the task's frozen authority")
    now = int(time.time())
    authorization = {"schema_version": 1, "proposal_id": proposal["proposal_id"],
                     "proposal_sha256": proposal["proposal_sha256"], "task_id": proposal["task_id"],
                     "task_nonce": proposal["task_nonce"], "signer_fingerprint": proposal["signer_fingerprint"],
                     "decisions": _decisions(proposal, decisions), "issued_at": now,
                     "expires_at": min(now + _ttl(ttl_seconds), proposal["expires_at"]),
                     "nonce": uuid.uuid4().hex}
    authorization["signature"] = hmac.new(key, canonical_json_bytes(authorization), hashlib.sha256).hexdigest()
    return authorization


def validate_application(store, task_id, proposal_id, authorization, key_path) -> tuple[dict, dict]:
    """Called again at the storage mutation boundary; a claimed approval is insufficient."""
    from . import command_adapter
    from .contract import validate_contract
    from .store import read_json
    from .workflow import identity

    state = store.load(task_id)
    trusted = state.get("revision_authority")
    if not trusted:
        raise RevisionError("Legacy task has no frozen operator authority; direct revision is forbidden")
    directory = proposal_directory(store, task_id, proposal_id)
    proposal = read_json(directory / "proposal.json")
    _check_proposal(proposal)
    if proposal_id in state.get("applied_revision_proposals", []):
        raise RevisionError("Revision authorization has already been consumed")
    if (proposal["task_id"] != task_id or proposal["task_nonce"] != trusted["task_nonce"]
            or proposal["signer_fingerprint"] != trusted["fingerprint"]
            or proposal["base_revision"] != state["revision"]
            or proposal["base_contract_sha256"] != state["contract_sha256"]):
        raise RevisionError("Proposal is not bound to this task and its current base contract")
    if sha256_json(proposal["base_contract"]) != sha256_json(store.current_contract(task_id)):
        raise RevisionError("Base contract changed")
    base_file = store.task_dir(task_id) / "authorities" / f"{state['revision']:04d}" / "selection.json"
    if sha256_json(read_json(base_file) if base_file.exists() else None) != sha256_json(proposal["base_selection"]):
        raise RevisionError("Base authority selection changed")
    contract = validate_contract(proposal["contract"])
    if contract["id"] != proposal["base_contract"]["id"] or contract["version"] <= proposal["base_contract"]["version"]:
        raise RevisionError("Revision must keep contract id and increase version")
    forbidden = [store.root, Path(state["workspace"])] + [Path(c["adapter"]["pack"])
                for c in contract["checks"] if c["adapter"]["kind"] == "command"]
    key = _key_bytes(key_path, forbidden)
    if hashlib.sha256(key).hexdigest() != trusted["fingerprint"]:
        raise RevisionError("Operator key does not match the task's frozen authority")
    auth_fields = {"schema_version", "proposal_id", "proposal_sha256", "task_id", "task_nonce",
                   "signer_fingerprint", "decisions", "issued_at", "expires_at", "nonce", "signature"}
    if not isinstance(authorization, dict) or set(authorization) != auth_fields:
        raise RevisionError("A signed, explicit operator authorization is required")
    unsigned = {k: v for k, v in authorization.items() if k != "signature"}
    signature = hmac.new(key, canonical_json_bytes(unsigned), hashlib.sha256).hexdigest()
    if not isinstance(authorization["signature"], str) or not hmac.compare_digest(signature, authorization["signature"]):
        raise RevisionError("Operator authorization signature is invalid")
    if any(authorization[field] != proposal[field] for field in
           ("proposal_id", "proposal_sha256", "task_id", "task_nonce", "signer_fingerprint")):
        raise RevisionError("Authorization refers to a different proposal or task")
    now = int(time.time())
    if (type(authorization["issued_at"]) is not int or type(authorization["expires_at"]) is not int
            or not proposal["created_at"] <= authorization["issued_at"] <= now < authorization["expires_at"] <= proposal["expires_at"]):
        raise RevisionError("Operator authorization expired or is not yet valid")
    _decisions(proposal, authorization["decisions"])
    selection = read_json(directory / "selection.json")
    if sha256_json(selection) != proposal["selection_sha256"]:
        raise RevisionError("Proposed verification selection changed")
    if sha256_json(selection["identity"]) != selection["sha256"] or sha256_json(identity(contract, selection["authorities"])) != sha256_json(selection["identity"]):
        raise RevisionError("Host or proposed verification identity changed; create a new proposal")
    for check in contract["checks"]:
        if check["adapter"]["kind"] == "command" and not command_adapter.verify(selection["authorities"][check["id"]]):
            raise RevisionError("Proposed frozen verification package or executable changed")
    record = {"proposal_id": proposal_id, "proposal_sha256": proposal["proposal_sha256"],
              "authorization_sha256": sha256_json(authorization), "signer_fingerprint": trusted["fingerprint"],
              "base_contract_sha256": proposal["base_contract_sha256"], "contract_sha256": proposal["contract_sha256"],
              "changes": proposal["changes"], "decisions": copy.deepcopy(authorization["decisions"]),
              "authorization": copy.deepcopy(authorization)}
    return proposal, record
