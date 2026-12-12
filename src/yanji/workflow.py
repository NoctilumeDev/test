"""Run a task from its agreed checks through repair attempts to code export.

This workflow trusts the host, task directory, and selected checking tools.
It does not isolate programs or authenticate arbitrary claims from callers.
"""
from __future__ import annotations

import hashlib
import json
import platform
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import testlab
import veritrail
from testlab.harness import observer_for, projected_facts
from veritrail.canonical import sha256_json

from . import agents, attempt_messages, command_adapter, delivery, exchange, revision
from .artifacts import checked_path, snapshot_tree, tree_identity, verify_snapshot
from .contract import validate_contract
from .proof import evaluate
from .store import TaskStore, read_json, write_json


def digest_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def host_sources() -> dict[str, Path]:
    result = {}
    for name, root in (("yanji", Path(__file__).parent),
                       ("testlab", Path(testlab.__file__).parent),
                       ("veritrail", Path(veritrail.__file__).parent)):
        for path in sorted(root.glob("*")):
            if path.suffix in {".py", ".c"}:
                result[name + "/" + path.name] = path
    return result


def identity(contract: dict, authorities: dict) -> dict:
    domains = {c["adapter"]["domain"] for c in contract["checks"]
               if c["adapter"]["kind"] == "builtin"}
    return {
        "sources": {name: digest_file(path) for name, path in host_sources().items()},
        "python": {"version": platform.python_version(), "binary": digest_file(Path(sys.executable))},
        "platform": sys.platform,
        "domain_tools": {d: getattr(observer_for(d), "identity", lambda: {})() for d in sorted(domains)},
        "authorities": authorities,
    }


def _overlap(left: Path, right: Path) -> bool:
    return left == right or left in right.parents or right in left.parents


class Product:
    def __init__(self, root: Path):
        self.root = checked_path(Path(root), exists=False)
        self.store = TaskStore(self.root)

    def _authority_file(self, task_id: str, revision: int) -> Path:
        return self.store.task_dir(task_id) / "authorities" / f"{revision:04d}" / "selection.json"

    def _freeze_authorities(self, task_id: str, contract: dict, revision: int) -> None:
        selection = self._authority_file(task_id, revision)
        self._freeze_authorities_at(task_id, contract, selection)

    def _freeze_authorities_at(self, task_id: str, contract: dict, selection: Path) -> None:
        selection.parent.mkdir(parents=True, exist_ok=False)
        authorities = {}
        workspace = Path(self.store.load(task_id)["workspace"])
        for check in contract["checks"]:
            adapter = check["adapter"]
            if adapter["kind"] == "command":
                pack = checked_path(Path(adapter["pack"]))
                if _overlap(pack, workspace) or _overlap(pack, self.root):
                    raise ValueError("Verifier pack must be separate from candidate and task store")
                authorities[check["id"]] = command_adapter.freeze(adapter, selection.parent / check["id"])
            else:
                authorities[check["id"]] = adapter
        current = identity(contract, authorities)
        write_json(selection, {"authorities": authorities, "identity": current,
                               "sha256": sha256_json(current)})

    def create(self, task_id: str, contract: dict, workspace: Path, *, revision_key: Path | None = None) -> dict:
        contract = validate_contract(contract)
        workspace = checked_path(Path(workspace))
        if _overlap(workspace, self.root):
            raise ValueError("Candidate workspace and host task store must be separate trees")
        tree_identity(workspace)
        forbidden = [workspace, self.root] + [Path(c["adapter"]["pack"]) for c in contract["checks"]
                                              if c["adapter"]["kind"] == "command"]
        authority = revision.bind_authority(revision_key, forbidden) if revision_key is not None else None
        with self.store.locked(task_id):
            state = self.store.create(task_id, contract, workspace, revision_authority=authority)
            try:
                self._freeze_authorities(task_id, contract, state["revision"])
            except Exception:
                state["status"] = "BLOCKED"
                self.store.save(task_id, state)
                raise
            self.store.append_event(task_id, "CONTRACT_SELECTED", {"revision": state["revision"]})
        return self.status(task_id)

    def propose_revision(self, task_id: str, contract: dict, ttl_seconds=3600) -> dict:
        contract = validate_contract(contract)
        with self.store.locked(task_id):
            state = self.store.load(task_id)
            if not state.get("revision_authority"):
                raise revision.RevisionError("Legacy task has no frozen operator authority; direct revision is forbidden")
            previous = self.store.current_contract(task_id)
            if contract["id"] != previous["id"] or contract["version"] <= previous["version"]:
                raise ValueError("Revision must keep contract id and increase version")
            proposal_id = "proposal-" + uuid.uuid4().hex
            directory = revision.proposal_directory(self.store, task_id, proposal_id)
            self._freeze_authorities_at(task_id, contract, directory / "selection.json")
            previous_file = self._authority_file(task_id, state["revision"])
            old_selection = read_json(previous_file) if previous_file.exists() else None
            proposal = revision.make_proposal(task_id, state, previous, contract, old_selection,
                                             read_json(directory / "selection.json"), proposal_id, ttl_seconds)
            write_json(directory / "proposal.json", proposal)
            self.store.append_event(task_id, "REVISION_PROPOSED", {"proposal_id": proposal_id,
                                                                   "proposal_sha256": proposal["proposal_sha256"]})
            return proposal

    def revise(self, task_id: str, proposal_id, authorization=None, key_path=None) -> dict:
        if not isinstance(proposal_id, str) or authorization is None or key_path is None:
            raise revision.RevisionError("Direct revision is forbidden; propose exact changes and supply signed operator authorization")
        with self.store.locked(task_id):
            state = self.store.revise(task_id, proposal_id=proposal_id, authorization=authorization, key_path=key_path)
            self.store.append_event(task_id, "REVISION_AUTHORIZED", {
                "proposal_id": proposal_id, "revision": state["revision"], "contract_sha256": state["contract_sha256"]})
        return self.status(task_id)

    @staticmethod
    def _commitment_status(state: dict) -> dict:
        changes = [{k: v for k, v in item.items() if k != "authorization"}
                   for item in state.get("revision_history", [])]
        return {"completion_scope": "current_frozen_contract_only",
                "original_contract_sha256": state.get("original_contract_sha256"),
                "original_goal": state.get("original_goal"), "authorized_changes": changes,
                "original_commitments_changed": any(
                    c["path"] != "/version" for item in changes for c in item["changes"])}

    def _selected(self, task_id: str) -> tuple[dict, dict, dict]:
        state = self.store.load(task_id)
        contract = validate_contract(self.store.current_contract(task_id))
        if sha256_json(contract) != state["contract_sha256"]:
            raise ValueError("Selected contract record changed")
        selection = read_json(self._authority_file(task_id, state["revision"]))
        if sha256_json(selection["identity"]) != selection["sha256"]:
            raise ValueError("Authority selection record changed")
        if identity(contract, selection["authorities"]) != selection["identity"]:
            raise ValueError("Host or selected verification tools changed; revise and reverify")
        for check in contract["checks"]:
            if check["adapter"]["kind"] == "command":
                if not command_adapter.verify(selection["authorities"][check["id"]]):
                    raise ValueError("Selected external verification package or executable changed")
        return state, contract, selection

    def verify(self, task_id: str) -> dict:
        with self.store.locked(task_id):
            state, contract, selection = self._selected(task_id)
            if contract["open_questions"] or state.get("questions"):
                raise ValueError("Resolve pending questions before verification; contract questions require revision")
            attempt_id, attempt = self.store.new_attempt(task_id)
            observations = {}
            try:
                snapshot = snapshot_tree(Path(state["workspace"]), attempt / "candidate")
                request = {"task_id": task_id, "attempt_id": attempt_id,
                           "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                           "candidate_sha256": snapshot["sha256"],
                           "contract_sha256": sha256_json(contract),
                           "tools_sha256": selection["sha256"]}
                write_json(attempt / "request.json", request)
                write_json(attempt / "contract.json", contract)
                write_json(attempt / "selection.json", selection)
                for name, source in host_sources().items():
                    target = attempt / "tool-sources" / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    data = source.read_bytes()
                    if hashlib.sha256(data).hexdigest() != selection["identity"]["sources"][name]:
                        raise ValueError("Host source changed during snapshot")
                    target.write_bytes(data)
                checks_root = attempt / "checks"
                checks_root.mkdir()
                questions = attempt_messages.begin(attempt, contract, request)
                for check in contract["checks"]:
                    check_id, spec = check["id"], check["adapter"]
                    try:
                        if spec["kind"] == "builtin":
                            domain = spec["domain"]
                            observer = observer_for(domain)
                            candidate = Path(snapshot["root"]) / contract["artifact"]["entrypoint"]
                            observed = observer.observe(candidate, checks_root / check_id)
                            projected = projected_facts(observed, domain)
                            original_validity = observed.get("fact_validity")
                            observed["fact_validity"] = {
                                key: (original_validity.get(key) is True if isinstance(original_validity, dict)
                                      else key in projected and type(value) is bool)
                                for key, value in observed["facts"].items()}
                        else:
                            options = ({"message": questions[check_id]}
                                       if spec.get("protocol") == exchange.PROTOCOL else {})
                            observed = command_adapter.observe(selection["authorities"][check_id],
                                                               Path(snapshot["root"]), request,
                                                               checks_root / check_id, **options)
                        observations[check_id] = observed
                        if (observed.get("process") or {}).get("status") == "ABORTED":
                            break
                    except KeyboardInterrupt:
                        observations[check_id] = {"facts": {}, "fact_validity": {}, "execution_complete": False,
                                                  "error": "ABORTED"}
                        break
                    except Exception as exc:
                        observations[check_id] = {"facts": {}, "fact_validity": {}, "execution_complete": False,
                                                  "error": f"{type(exc).__name__}: {exc}"}
                write_json(attempt / "observations.json", observations)
                attempt_messages.observed(attempt, observations, questions)
                frozen, received = attempt_messages.inputs(attempt, contract, request, observations)
                result = evaluate(frozen, request, received, attempt / "acceptance")
                attempt_messages.decided(attempt, contract, request)
                write_json(attempt / "result.json", result)
                receipt = {"message_protocol": exchange.PROTOCOL, "request": request, "candidate": snapshot,
                           "contract_sha256": request["contract_sha256"], "tools_sha256": request["tools_sha256"],
                           "execution_status": result["execution_status"], "m_verdict": result["m_verdict"],
                           "files": tree_identity(attempt)["files"]}
                write_json(attempt / "receipt.json", receipt)
                checked = self._recheck(task_id)
                state = self.store.load(task_id)
                state["status"] = ("PASSED" if checked["delivery_eligible"] else
                                   "NEEDS_REPAIR" if checked["m_verdict"] == "FAIL" else "PENDING")
                self.store.save(task_id, state)
                self.store.append_event(task_id, "VERIFIED", {"attempt_id": attempt_id,
                                        "m_verdict": checked["m_verdict"], "delivery_eligible": checked["delivery_eligible"]})
                return checked
            except (Exception, KeyboardInterrupt) as exc:
                state = self.store.load(task_id)
                state["status"] = "PENDING"
                self.store.save(task_id, state)
                self.store.append_event(task_id, "ATTEMPT_INTERRUPTED", {"attempt_id": attempt_id,
                                        "error": f"{type(exc).__name__}: {exc}"})
                raise

    def _recheck(self, task_id: str, *, trace=None) -> dict:
        """Rerun the checks while the caller holds the task lock; do not trust saved PASS."""
        checked = {"delivery_eligible": False, "m_verdict": "UNAVAILABLE", "reasons": [], "feedback": []}
        try:
            state, contract, selection = self._selected(task_id)
            if contract["open_questions"] or state.get("questions"):
                checked["reasons"].append("UNRESOLVED_QUESTIONS")
            if not state.get("latest_attempt"):
                checked["reasons"].append("NO_CURRENT_ATTEMPT")
                return checked
            attempt = self.store.task_dir(task_id) / "attempts" / state["latest_attempt"]
            receipt = read_json(attempt / "receipt.json")
            files = tree_identity(attempt)["files"]
            files.pop("receipt.json", None)
            if files != receipt["files"]:
                checked["reasons"].append("RETAINED_EVIDENCE_CHANGED_OR_MISSING")
            request = read_json(attempt / "request.json")
            if request != receipt["request"] or request["task_id"] != task_id or request["attempt_id"] != state["latest_attempt"]:
                checked["reasons"].append("ATTEMPT_BINDING_CHANGED")
            snapshot = receipt["candidate"]
            if Path(snapshot["root"]).resolve() != (attempt / "candidate").resolve():
                checked["reasons"].append("CANDIDATE_LOCATION_CHANGED")
            verify_snapshot(snapshot)
            if tree_identity(Path(state["workspace"]))["sha256"] != snapshot["sha256"]:
                checked["reasons"].append("CANDIDATE_CHANGED")
            if request["candidate_sha256"] != snapshot["sha256"]:
                checked["reasons"].append("CANDIDATE_BINDING_CHANGED")
            if read_json(attempt / "contract.json") != contract or request["contract_sha256"] != sha256_json(contract):
                checked["reasons"].append("CONTRACT_CHANGED")
            if read_json(attempt / "selection.json") != selection or request["tools_sha256"] != selection["sha256"]:
                checked["reasons"].append("TOOLS_CHANGED")
            if checked["reasons"]:
                return checked
            observations = read_json(attempt / "observations.json")
            if receipt.get("message_protocol") != exchange.PROTOCOL:
                raise ValueError("Missing attempt message protocol")
            try:
                contract, observations = attempt_messages.inputs(
                    attempt, contract, request, observations,
                    source=read_json(attempt / "acceptance" / "acceptance-report.json"))
            except ValueError:
                if observations != {}:
                    raise
                # Retained messages cannot replace absent observations. Replay with
                # zero evidence so M can still show what the empty record supports.
                checked["reasons"].append("OBSERVATIONS_MISSING_OR_INCONSISTENT")
            checked["aborted"] = any(item.get("error") == "ABORTED" or
                                     (item.get("process") or {}).get("status") == "ABORTED"
                                     for item in observations.values())
            # On delivery M writes its report before the host sees the returned value.
            output = trace.capture_source() if trace is not None else None
            result = evaluate(contract, request, observations, output)
            recorded = read_json(attempt / "result.json")
            for key in ("m_verdict", "execution_status", "ledger", "feedback", "method"):
                if result.get(key) != recorded.get(key):
                    checked["reasons"].append("PROOF_RECORD_CHANGED:" + key)
            if result["m_verdict"] != receipt["m_verdict"] or result["execution_status"] != receipt["execution_status"]:
                checked["reasons"].append("RECEIPT_RESULT_CHANGED")
            checked.update(m_verdict=result["m_verdict"], execution_status=result["execution_status"],
                           feedback=result["feedback"], ledger=result["ledger"], candidate=snapshot, request=request,
                           method=result.get("method"))
            if result["m_verdict"] != "PASS":
                checked["reasons"].append("M_" + result["m_verdict"])
            if result["execution_status"] != "COMPLETED":
                checked["reasons"].append("EXECUTION_INCOMPLETE")
            checked["delivery_eligible"] = not checked["reasons"]
        except (Exception,) as exc:
            checked["reasons"].append(f"INVALID_OR_MISSING_RECORD:{type(exc).__name__}:{exc}")
        return checked

    def status(self, task_id: str) -> dict:
        with self.store.locked(task_id):
            state = self.store.load(task_id)
            checked = self._recheck(task_id)
            effective = state["status"]
            if effective in {"PASSED", "DELIVERED"} and not checked["delivery_eligible"]:
                effective = "STALE"
            return {"task_id": task_id, "status": effective, "recorded_status": state["status"],
                    "revision": state["revision"], "attempts": state["attempts"],
                    "questions": state.get("questions", []), **self._commitment_status(state), **checked}

    def work_order(self, task_id: str) -> dict:
        with self.store.locked(task_id):
            state = self.store.load(task_id)
            return {"schema_version": 1, "task_id": task_id, "revision": state["revision"],
                    "contract": self.store.current_contract(task_id), "workspace": state["workspace"],
                    "answers": state.get("answers", []), "questions": state.get("questions", []),
                    **self._commitment_status(state),
                    "feedback": self._recheck(task_id),
                    "protocol": {"actions": ["candidate", "ask", "blocked"],
                                 "completion": "Only host verification and delivery may establish completion; candidate action requests verification."}}

    def answer(self, task_id: str, text: str) -> dict:
        if not text.strip():
            raise ValueError("Answer must not be empty")
        with self.store.locked(task_id):
            state = self.store.load(task_id)
            record = {"questions": state.get("questions", []), "answer": text}
            state.setdefault("answers", []).append(record)
            state["questions"] = list(self.store.current_contract(task_id)["open_questions"])
            state["status"] = "NEEDS_INPUT" if state["questions"] else "READY"
            self.store.save(task_id, state)
            self.store.append_event(task_id, "ANSWER_RECORDED", record)
        return self.status(task_id)

    def run_agent(self, task_id: str, spec: dict, max_attempts: int) -> dict:
        # A task has one active owner. Nested calls reuse the same thread's OS
        # lock; another process cannot revise/verify/export midway through a run.
        with self.store.locked(task_id):
            return self._run_agent_locked(task_id, spec, max_attempts)

    def _run_agent_locked(self, task_id: str, spec: dict, max_attempts: int) -> dict:
        if isinstance(max_attempts, bool) or not 1 <= max_attempts <= 100:
            raise ValueError("max_attempts must be between 1 and 100")
        for _ in range(max_attempts):
            order = self.work_order(task_id)
            if order["contract"]["open_questions"] or order["questions"]:
                return {"stop_reason": "NEEDS_INPUT", **self.status(task_id)}
            if order["feedback"]["delivery_eligible"]:
                return {"stop_reason": "VERIFIED", **self.status(task_id)}
            directory = self.store.task_dir(task_id) / "agent-runs" / ("agent-" + uuid.uuid4().hex)
            response = agents.invoke(spec, order, Path(order["workspace"]), directory)
            with self.store.locked(task_id):
                state = self.store.load(task_id)
                self.store.append_event(task_id, "AGENT_RESPONSE", {"directory": str(directory), "response": response})
                if state["revision"] != order["revision"]:
                    return {"stop_reason": "CONTRACT_CHANGED", "delivery_eligible": False}
                if response["action"] == "ask":
                    state["questions"] = response["questions"]
                    state["status"] = "NEEDS_INPUT"
                elif response["action"] == "blocked":
                    state["status"] = "BLOCKED"
                self.store.save(task_id, state)
            if response["action"] != "candidate":
                stop = "ABORTED" if (response.get("process") or {}).get("status") == "ABORTED" else response["action"].upper()
                return {**self.status(task_id), "stop_reason": stop, "aborted": stop == "ABORTED", "agent_response": response}
            result = self.verify(task_id)
            if result.get("aborted"):
                return {"stop_reason": "ABORTED", **self.status(task_id)}
            if result["delivery_eligible"]:
                return {"stop_reason": "VERIFIED", **self.status(task_id)}
        return {"stop_reason": "BUDGET_EXHAUSTED", **self.status(task_id)}

    def deliver(self, task_id: str, destination: Path) -> dict:
        return delivery.export(self.store, task_id, Path(destination), self._recheck, capture_source=True)
