"""Publish only a freshly reverified current candidate, never an Agent claim."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import uuid

from veritrail.canonical import sha256_json
from yanji.artifacts import checked_path, paths_overlap, snapshot_tree, tree_identity, verify_snapshot
from yanji.store import TaskStore, write_json


class DeliveryError(ValueError):
    pass


def export(store: TaskStore, task_id: str, destination: Path, verifier) -> dict:
    """The trusted callback must independently re-evaluate M and all bindings.

    No report file or caller-supplied PASS bit is itself an admission source.
    The exported artifact is immutable to this application, not to a hostile
    process with full access to the same OS account and trusted host files.
    """
    with store.locked(task_id):
        state = store.load(task_id)
        destination = checked_path(destination, exists=False)
        workspace = checked_path(Path(state["workspace"]))
        if paths_overlap(destination, workspace) or paths_overlap(destination, store.root):
            raise DeliveryError("Export destination must not contain, or be contained by, workspace/task storage")
        if destination.exists():
            raise FileExistsError(f"Export destination already exists: {destination}")
        if state["latest_attempt"] is None:
            raise DeliveryError("No attempt exists to independently verify")
        verified = verifier(task_id)
        if verified.get("delivery_eligible") is not True or verified.get("m_verdict") != "PASS":
            store.append_event(task_id, "DELIVERY_BLOCKED", {"reasons": verified.get("reasons", []),
                                                          "m_verdict": verified.get("m_verdict")})
            raise DeliveryError("Independent current verification did not authorize delivery")
        current = store.load(task_id)
        if any(current[key] != state[key] for key in ("revision", "contract_sha256", "latest_attempt", "workspace")):
            raise DeliveryError("Task coordinates changed during verification")
        if current["questions"]:
            raise DeliveryError("Unresolved questions prohibit delivery")
        request, candidate = verified.get("request"), verified.get("candidate")
        if not isinstance(request, dict) or request.get("contract_sha256") != current["contract_sha256"]:
            raise DeliveryError("Verified request is not bound to the current frozen contract")
        verify_snapshot(candidate)
        snapshot_root = checked_path(Path(candidate["root"]))
        attempt_root = checked_path(store.task_dir(task_id) / "attempts" / current["latest_attempt"])
        if snapshot_root == attempt_root or not snapshot_root.is_relative_to(attempt_root):
            raise DeliveryError("Verified snapshot does not belong to the latest attempt")
        if tree_identity(workspace)["sha256"] != candidate["sha256"]:
            raise DeliveryError("Current workspace differs from the verified candidate")
        destination.parent.mkdir(parents=True, exist_ok=True)
        staging = destination.parent / (".yanji-export-incomplete-" + uuid.uuid4().hex)
        staging.mkdir()
        exported = snapshot_tree(snapshot_root, staging / "artifact")
        verify_snapshot(candidate)
        if exported["sha256"] != candidate["sha256"] or tree_identity(workspace)["sha256"] != candidate["sha256"]:
            raise DeliveryError(f"Candidate changed during export; incomplete output retained at {staging}")
        receipt = {"schema_version": 1, "task_id": task_id, "attempt_id": current["latest_attempt"],
                   "contract_revision": current["revision"], "contract_sha256": current["contract_sha256"],
                   "request": request, "request_sha256": sha256_json(request),
                   "candidate": {"sha256": candidate["sha256"], "files": candidate["files"], "root": "artifact"},
                   "m_verdict": verified["m_verdict"], "delivery_eligible": True,
                   "created_at": datetime.now(timezone.utc).isoformat()}
        write_json(staging / "receipt.json", receipt)
        receipt_sha = hashlib.sha256((staging / "receipt.json").read_bytes()).hexdigest()
        verify_snapshot(exported)
        if destination.exists():
            raise FileExistsError(f"Export destination appeared before publication: {destination}")
        os.rename(staging, destination)
        delivered = {**exported, "root": str(destination / "artifact")}
        verify_snapshot(delivered)
        delivery = {"destination": str(destination), "receipt_sha256": receipt_sha,
                    "candidate_sha256": candidate["sha256"], "contract_sha256": current["contract_sha256"],
                    "attempt_id": current["latest_attempt"]}
        current.update(status="DELIVERED", delivery=delivery)
        current.setdefault("deliveries", []).append(delivery)
        store.save(task_id, current)
        store.append_event(task_id, "DELIVERY_EXPORTED", delivery)
        return {**delivery, "receipt": receipt, "candidate": delivered}
