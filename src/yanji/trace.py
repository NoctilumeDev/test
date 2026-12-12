"""Record a local delivery without giving the record reader control of delivery.

Each request has its own directory. M writes directly into source/ and the
delivery code records the value it received. Both writers run under the same
host account. The history helps detect missing files but cannot authenticate
that account or establish who authorized an action.
"""
from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import uuid

from veritrail.canonical import sha256_bytes, sha256_json
from veritrail.errors import VeriTrailError
from veritrail.jsonio import load_json_object_bytes, read_stable_bytes

from . import exchange
from .artifacts import checked_path
from .proof import ReportTarget
from .store import TaskStore, read_json, write_json


DELIVERY_FILES = {"verdict": "source/acceptance-report.json", "received": "received.json",
                  "export": "outcome.json"}


def delivery_message(event, request, originals, hashes, recorded_at):
    """Keep M's verdict and the value seen by delivery in separate messages."""
    name = DELIVERY_FILES[event]
    original = originals[name]
    evidence = [{"path": name, "sha256": hashes[name]}]
    missing = []
    if event == "verdict":
        version = original["subject"]["version"]
        data = {k: original[k] for k in ("verdict", "execution_status", "rule_results")}
        missing = original["missing_evidence"]
    elif event == "received":
        version = original["candidate_sha256"]
        data = {k: original[k] for k in ("attempt_id", "m_verdict", "execution_status",
                                         "delivery_eligible", "reasons")}
    else:
        version = original["candidate_sha256"]
        # A rejected delivery can have a checked version but no staged copy.
        if version is None and originals.get("received.json", {}).get("candidate_sha256"):
            version = originals["received.json"]["candidate_sha256"]
            evidence.append({"path": "received.json", "sha256": hashes["received.json"]})
        data = {k: original[k] for k in ("attempt_id", "status", "published", "destination", "receipt_sha256")}
    return exchange.make(event, task_id=request["task_id"], object_id=request["object_id"],
                         contract_sha256=request["contract_sha256"], run_id=request["delivery_id"],
                         version=version, recorded_at=recorded_at,
                         data=data, missing=missing, evidence=evidence)


def _save_messages(directory, request, recorded_at):
    """Report recording failures in history without changing the export decision."""
    originals, hashes, messages = {}, {}, {}
    for event, name in DELIVERY_FILES.items():
        try:
            path = checked_path(directory / name, exists=False)
            if not path.exists():
                continue
            raw = read_stable_bytes(path, label=name, max_bytes=32 * 1024 * 1024)
            hashes[name] = sha256_bytes(raw)
            originals[name] = load_json_object_bytes(raw, name=name, label=name)
            message = delivery_message(event, request, originals, hashes, recorded_at)
            root = checked_path(directory / "messages", exists=False)
            root.mkdir(exist_ok=True)
            output = root / f"{event}.json"
            exchange.save(output, message)
            messages[event] = sha256_bytes(read_stable_bytes(checked_path(output), label=event,
                                                            max_bytes=32 * 1024 * 1024))
        except (OSError, ValueError, KeyError, TypeError, RecursionError, VeriTrailError):
            messages[event] = None
    return hashes, messages


class DeliveryTrace:
    """Use exclusive writes. A stopped process may leave only the first records."""

    def __init__(self, store: TaskStore, state: dict, destination: Path):
        self.store = store
        self.task_id = state["id"]
        self.delivery_id = "delivery-" + uuid.uuid4().hex
        self.directory = checked_path(
            store.task_dir(self.task_id) / "deliveries" / self.delivery_id, exists=False)
        self.directory.mkdir(parents=True)
        try:
            # Use the same path as the export event, including Windows aliases.
            requested = str(checked_path(destination, exists=False))
        except (OSError, ValueError):
            # The exporter still checks the path. Keep the request even if it fails.
            requested = os.path.abspath(destination)
        self.fields = {
            "schema_version": 1, "delivery_id": self.delivery_id, "task_id": self.task_id,
            "attempt_id": state["latest_attempt"], "contract_revision": state["revision"],
            "contract_sha256": state["contract_sha256"], "destination": requested,
        }
        self.verification_started = False
        self.published = False
        self.receipt_sha256 = None
        self.candidate_sha256 = None
        contract = read_json(store.task_dir(self.task_id) / "contracts" / f"{state['revision']:04d}.json")
        self.request = self._record("request.json", object_id=contract["id"], message_protocol=exchange.PROTOCOL)
        store.append_event(self.task_id, "DELIVERY_REQUESTED", {
            "delivery_id": self.delivery_id, "request_sha256": sha256_json(self.request),
        })

    def _record(self, name: str, **values) -> dict:
        record = {**self.fields, "created_at": datetime.now(timezone.utc).isoformat(), **values}
        write_json(self.directory / name, record)
        return record

    def capture_source(self) -> ReportTarget:
        self.verification_started = True
        return ReportTarget(self.directory / "source", self.delivery_id)

    def received(self, verified: dict) -> None:
        # Capture the delivery input before any gate or export code acts on it.
        candidate = verified.get("candidate")
        self._record("received.json",
                     m_verdict=verified.get("m_verdict"),
                     execution_status=verified.get("execution_status"),
                     delivery_eligible=verified.get("delivery_eligible"),
                     reasons=verified.get("reasons"), request=verified.get("request"),
                     candidate_sha256=candidate.get("sha256") if isinstance(candidate, dict) else None)

    def staged(self, receipt: dict, receipt_sha256: str) -> None:
        # Staging may succeed even if the final rename or a later check fails.
        write_json(self.directory / "receipt.json", receipt)
        self.receipt_sha256 = receipt_sha256
        self.candidate_sha256 = receipt["candidate"]["sha256"]

    def finish(self, status: str, error: BaseException | None = None) -> None:
        failure = {"error": type(error).__name__, "detail": str(error)} if error is not None else {}
        outcome = self._record("outcome.json", status=status, verification_started=self.verification_started,
                               staging=getattr(self, "staging", None),
                               published=self.published, receipt_sha256=self.receipt_sha256,
                               candidate_sha256=self.candidate_sha256, **failure)
        recorded_at = datetime.now(timezone.utc).isoformat()
        hashes, messages = _save_messages(self.directory, self.request, recorded_at)
        self.store.append_event(self.task_id, "DELIVERY_FINISHED", {
            "delivery_id": self.delivery_id, "outcome_sha256": sha256_json(outcome),
            "source_sha256": hashes.get(DELIVERY_FILES["verdict"]),
            "received_sha256": hashes.get(DELIVERY_FILES["received"]),
            "message_sha256": messages, "messages_recorded_at": recorded_at,
        })
