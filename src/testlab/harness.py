"""A small host gate around the unmodified M acceptance API.

The host, observer and retained receipt are trusted. Hashes bind artifacts;
they do not authenticate a hostile process that can rewrite the entire host.
"""
from __future__ import annotations

import hashlib
import json
import platform
import sqlite3
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import veritrail
from veritrail.acceptance_evaluation import evaluate_acceptance
from veritrail.acceptance_plan import observation_spec_digest, seal_acceptance_plan
from veritrail.acceptance_reporting import create_acceptance_bundle
from veritrail.canonical import sha256_json
from veritrail.evidence import import_evidence_document

from testlab import ledger


def file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected an object: {path.name}")
    return value


def write_json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8", newline="\n")


def tool_identity() -> dict:
    files = {}
    for package in (Path(__file__).parent, Path(veritrail.__file__).parent):
        for path in sorted(package.glob("*.py")):
            files[f"{package.name}/{path.name}"] = file_digest(path)
    return {
        "sources": files,
        "python_version": platform.python_version(),
        "python_binary": file_digest(Path(sys.executable)),
        "sqlite_version": sqlite3.sqlite_version,
        "platform": sys.platform,
    }


def make_plan(contract: dict, request: dict) -> dict:
    spec = {
        "id": "ledger-spec",
        "contract": {"id": contract["id"], "version": str(contract["version"])},
        "evidence_type": "test.ledger.observation",
        "coordinates": request,
        "projections": contract["required_facts"] + contract["experiment_preconditions"],
        "canonicalization_profile": "veritrail-json-c14n/1",
    }
    def rule(name: str, path: str, right: object) -> dict:
        return {"id": name, "left": {"requirement_id": "ledger-evidence", "path": path}, "operator": "eq", "right": right}
    assertions = [dict(rule(name.replace("_", "-"), f"/facts/{name}", True), severity="HARD") for name in contract["required_facts"]]
    sufficient = [rule("coverage-complete", "/metadata/veritrail_observation/coverage", "COMPLETE")]
    sufficient += [rule("pre-" + name.replace("_", "-"), f"/facts/{name}", True) for name in contract["experiment_preconditions"]]
    return seal_acceptance_plan({
        "plan_kind": "ACCEPTANCE", "schema_version": "0.1",
        "plan_id": "sqlite-transfer", "version": contract["version"],
        "subject": {"id": "candidate", "version": request["candidate_sha256"], "source_ref": "sha256:" + request["candidate_sha256"]},
        "question": "Does this exact candidate meet the bounded SQLite transfer contract?",
        "governance": {"claim_owner_ref": "testlab-experiment", "drafter_ref": "agent", "seal_authority_ref": "host-selected-contract", "seal_decision": "CONFIRMED"},
        "observation_specs": [spec],
        "evidence_requirements": [{"id": "ledger-evidence", "observation_spec_id": "ledger-spec", "cardinality": "EXACTLY_ONE"}],
        "sufficiency_rules": sufficient,
        "integrity_rules": [
            rule("same-request", "/metadata/veritrail_observation/request_seal_digest", sha256_json(request)),
            rule("same-run", "/metadata/veritrail_observation/collection_session_id", request["run_id"]),
        ],
        "assertions": assertions,
        "resource_budget": {"max_artifact_bytes": 2097152},
        "change_scope": {"level": "EXPERIMENT", "owner": "testlab", "consumers": ["delivery-readback"]},
        "reproduction_steps": ["Run the host ledger experiment with the selected candidate and contract in a fresh directory."],
        "cleanup_steps": ["Observer closes SQLite and reaps its owned subprocesses; retain the run directory."],
    })


def projected_facts(observation: dict) -> dict:
    """A missing/unfinished experiment is not a false domain proposition."""
    facts = dict(observation["facts"])
    validity = observation.get("scenario_validity", {})
    for scenario, fact in {
        "normal": "normal_payment_consistent",
        "concurrent": "concurrent_idempotent",
        "lost_ack": "lost_ack_retry_idempotent",
        "rollback": "rollback_atomic",
    }.items():
        if validity.get(scenario) is not True:
            facts.pop(fact, None)
    return facts


def evidence_document(plan: dict, request: dict, observation: dict) -> dict:
    facts = projected_facts(observation)
    return {
        "schema_version": "0.1", "evidence_type": "test.ledger.observation",
        "source": "testlab-ledger/0.1",
        "captured_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "facts": facts,
        "metadata": {"veritrail_observation": {
            "schema_version": "0.1", "canonicalization_profile": "veritrail-json-c14n/1",
            "plan_digest": plan["seal"]["digest"],
            "observation_spec_digest": observation_spec_digest(plan["observation_specs"][0]),
            "request_seal_digest": sha256_json(request),
            "collection_session_id": request["run_id"], "collector_role": "host-sqlite-observer",
            "coverage": "COMPLETE" if observation["execution_complete"] else "PARTIAL",
            "normalization_semantics_version": "testlab/0.1", "facts_digest": sha256_json(facts),
        }},
    }


def inventory(root: Path) -> dict:
    return {p.relative_to(root).as_posix(): file_digest(p) for p in sorted(root.rglob("*")) if p.is_file() and p != root / "receipt.json"}


def run(candidate: Path, contract_path: Path, output: Path) -> dict:
    """Execute a trusted fixture and retain a new run. Never overwrite history."""
    candidate, contract_path, output = candidate.resolve(), contract_path.resolve(), output.resolve()
    # Read once; the bytes hashed here are exactly the bytes passed to the observer.
    candidate_bytes, contract_bytes = candidate.read_bytes(), contract_path.read_bytes()
    contract = json.loads(contract_bytes)
    identity = tool_identity()
    request = {
        "run_id": "run-" + uuid.uuid4().hex,
        "candidate_sha256": hashlib.sha256(candidate_bytes).hexdigest(),
        "contract_sha256": hashlib.sha256(contract_bytes).hexdigest(),
        "tools_sha256": sha256_json(identity),
    }
    plan = make_plan(contract, request)
    output.mkdir(parents=True, exist_ok=False)
    (output / "candidate.py").write_bytes(candidate_bytes)
    (output / "contract.json").write_bytes(contract_bytes)
    write_json(output / "request.json", request)
    write_json(output / "tool-identity.json", identity)
    write_json(output / "plan.json", plan)
    evidence_paths = []
    execution_status = "ERROR"
    try:
        observation = ledger.observe(output / "candidate.py", output / "observation")
        write_json(output / "observation.json", observation)
        execution_status = "COMPLETED" if observation["execution_complete"] else "ERROR"
        write_json(output / "evidence.json", evidence_document(plan, request, observation))
        evidence_paths = [output / "evidence.json"]
    except (Exception, KeyboardInterrupt) as exc:
        execution_status = "ABORTED" if isinstance(exc, KeyboardInterrupt) else "ERROR"
        write_json(output / "execution-error.json", {"type": type(exc).__name__, "detail": str(exc)})
    report = create_acceptance_bundle(plan=plan, evidence_paths=evidence_paths, output=output / "acceptance", acceptance_id=request["run_id"], execution_status=execution_status)
    receipt = {"schema_version": 1, "request": request, "execution_status": execution_status, "m_verdict": report["verdict"], "files": inventory(output)}
    write_json(output / "receipt.json", receipt)
    return check(candidate, contract_path, output)


def check(candidate: Path, contract_path: Path, output: Path) -> dict:
    """Re-evaluate M and artifact identity at the point of delivery/readback.

    The receipt is a trusted host record, not a cryptographic signature. This
    function grants a point-in-time local eligibility result, not deployment.
    """
    reasons = []
    verdict = "UNAVAILABLE"
    execution = "UNKNOWN"
    try:
        receipt = read_json(output / "receipt.json")
        request = receipt["request"]
        execution = receipt["execution_status"]
        if file_digest(candidate) != request["candidate_sha256"]:
            reasons.append("CANDIDATE_CHANGED")
        if file_digest(contract_path) != request["contract_sha256"]:
            reasons.append("CONTRACT_CHANGED")
        if sha256_json(tool_identity()) != request["tools_sha256"]:
            reasons.append("TOOLS_CHANGED")
        actual_files = inventory(output)
        if actual_files != receipt["files"]:
            reasons.append("RETAINED_EVIDENCE_CHANGED_OR_MISSING")
        if reasons:
            return {"delivery_eligible": False, "m_verdict": verdict, "execution_status": execution, "reasons": reasons}
        if read_json(output / "request.json") != request:
            raise ValueError("Request record mismatch")
        if file_digest(output / "candidate.py") != request["candidate_sha256"] or file_digest(output / "contract.json") != request["contract_sha256"]:
            raise ValueError("Execution snapshot mismatch")
        plan = read_json(output / "plan.json")
        expected = make_plan(read_json(contract_path), request)
        if plan != expected:
            raise ValueError("Plan differs from selected contract and run")
        evidence = []
        if (output / "evidence.json").exists():
            doc = read_json(output / "evidence.json")
            observed = read_json(output / "observation.json")
            if doc["facts"] != projected_facts(observed):
                raise ValueError("Evidence differs from independent observation")
            if (execution == "COMPLETED") != observed["execution_complete"]:
                raise ValueError("Observation execution status mismatch")
            evidence = [import_evidence_document(doc, "evidence.json")]
        result = evaluate_acceptance(plan, evidence, execution)
        verdict = result["verdict"]
        if verdict != receipt["m_verdict"] or verdict != read_json(output / "acceptance" / "acceptance-report.json")["verdict"]:
            reasons.append("VERDICT_RECORD_MISMATCH")
        if execution != "COMPLETED":
            reasons.append("EXECUTION_INCOMPLETE")
        if verdict != "PASS":
            reasons.append("M_" + verdict)
    except (Exception,) as exc:
        reasons.append("INVALID_OR_MISSING_RECORD:" + type(exc).__name__)
    return {"delivery_eligible": not reasons, "m_verdict": verdict, "execution_status": execution, "reasons": reasons}

