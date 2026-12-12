"""Record a local delivery without giving the record reader control of delivery.

Each request has its own directory. M writes directly into source/ and the
delivery code records the value it received. Both writers run under the same
host account. The history helps detect missing files but cannot authenticate
that account or establish who authorized an action.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import uuid

from veritrail.canonical import sha256_json

from .artifacts import checked_path
from .proof import ReportTarget
from .store import TaskStore, write_json


def _file_digest(path: Path) -> str | None:
    path = checked_path(path, exists=False)
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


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
        request = self._record("request.json")
        store.append_event(self.task_id, "DELIVERY_REQUESTED", {
            "delivery_id": self.delivery_id, "request_sha256": sha256_json(request),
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
        self.store.append_event(self.task_id, "DELIVERY_FINISHED", {
            "delivery_id": self.delivery_id, "outcome_sha256": sha256_json(outcome),
            "source_sha256": _file_digest(self.directory / "source" / "acceptance-report.json"),
            "received_sha256": _file_digest(self.directory / "received.json"),
        })
