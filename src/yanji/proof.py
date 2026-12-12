"""Give usable observations to the unchanged M engine for one acceptance check.

Each adapter decides which measurements can be used. For example, if the
baseline program fails to compile, comparisons that depend on it are unusable.
A failed prerequisite does not erase another independently observed failure.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import re

from veritrail.acceptance_evaluation import evaluate_acceptance
from veritrail.acceptance_plan import observation_spec_digest, seal_acceptance_plan
from veritrail.acceptance_reporting import create_acceptance_bundle_from_imported
from veritrail.canonical import canonical_json_bytes, sha256_json
from veritrail.evidence import import_evidence_document

from .contract import ContractError, contract_digest, is_operand, validate_contract
from .method import compiled_obligations, report as method_report


SHA256 = re.compile(r"^[0-9a-f]{64}$")
REFERENCE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")


def _id(prefix: str, value: str) -> str:
    readable = prefix + value
    return readable if len(readable) <= 64 and re.fullmatch(r"[a-z0-9][a-z0-9._-]+", readable) else prefix + sha256_json(value)[:40]


def _request(contract: dict, request: dict) -> None:
    if not isinstance(request, dict):
        raise ContractError("request must be an object")
    for key in ("candidate_sha256", "contract_sha256", "tools_sha256"):
        if not isinstance(request.get(key), str) or not SHA256.fullmatch(request[key]):
            raise ContractError(f"request.{key} must be a lowercase SHA-256")
    for key in ("task_id", "attempt_id"):
        if not isinstance(request.get(key), str) or not REFERENCE.fullmatch(request[key]):
            raise ContractError(f"request.{key} must be a stable identifier")
    if request["contract_sha256"] != contract_digest(contract):
        raise ContractError("contract does not match the frozen request digest")
    try:
        timestamp = datetime.fromisoformat(request["created_at"].replace("Z", "+00:00"))
        if timestamp.tzinfo is None:
            raise ValueError("timezone missing")
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise ContractError("request.created_at must be a frozen ISO-8601 timestamp with timezone") from error
    try:
        canonical_json_bytes(request)
    except (TypeError, ValueError) as error:
        raise ContractError("request must be finite JSON") from error


def _operand(value: dict) -> dict:
    return {"requirement_id": _id("check-", value["check"]), "path": value["path"]}


def make_plan(contract: dict, request: dict) -> dict:
    contract = validate_contract(contract)
    _request(contract, request)
    if contract["open_questions"]:
        raise ContractError("unresolved open_questions block acceptance and delivery")
    obligations = contract["obligations"] + compiled_obligations(contract, request)
    specs, requirements, sufficient, integrity, assertions = [], [], [], [], []
    for check in contract["checks"]:
        check_id = check["id"]
        requirement = _id("check-", check_id)
        spec_id = _id("spec-", check_id)
        paths = set()
        for obligation in obligations:
            for value in (obligation["left"], obligation["right"]):
                if is_operand(value) and value["check"] == check_id:
                    paths.add(value["path"])
        specs.append({"id": spec_id, "contract": {"id": contract["id"], "version": str(contract["version"])},
            "evidence_type": _id("yanji.check.", check_id), "coordinates": {
                "check_id": check_id, "task_id": request["task_id"], "attempt_id": request["attempt_id"],
                "candidate_sha256": request["candidate_sha256"], "contract_sha256": request["contract_sha256"],
                "tools_sha256": request["tools_sha256"]},
            "projections": sorted(paths), "canonicalization_profile": "veritrail-json-c14n/1"})
        requirements.append({"id": requirement, "observation_spec_id": spec_id, "cardinality": "EXACTLY_ONE"})
        sufficient.append({"id": _id("complete-", check_id),
            "left": {"requirement_id": requirement, "path": "/metadata/veritrail_observation/coverage"},
            "operator": "eq", "right": "COMPLETE"})
        for name, path, expected in (
            ("request-", "request_seal_digest", sha256_json(request)),
            ("attempt-", "collection_session_id", request["attempt_id"]),
        ):
            integrity.append({"id": _id(name, check_id),
                "left": {"requirement_id": requirement, "path": "/metadata/veritrail_observation/" + path},
                "operator": "eq", "right": expected})
    for obligation in obligations:
        right = obligation["right"]
        rule = {"id": _id("obligation-", obligation["id"]), "left": _operand(obligation["left"]),
                "operator": obligation["operator"], "right": _operand(right) if is_operand(right) else copy.deepcopy(right)}
        if obligation["kind"] == "precondition":
            sufficient.append(rule)
        else:
            rule["severity"] = obligation.get("severity", "HARD")
            assertions.append(rule)
    return seal_acceptance_plan({"plan_kind": "ACCEPTANCE", "schema_version": "0.1",
        "plan_id": _id("contract-", contract["id"]), "version": contract["version"],
        "subject": {"id": "candidate", "version": request["candidate_sha256"], "source_ref": "sha256:" + request["candidate_sha256"]},
        "question": f"Do all frozen obligations in contract {contract['id']} version {contract['version']} hold?",
        "governance": {"claim_owner_ref": "yanji-task", "drafter_ref": "operator-or-agent",
                       "seal_authority_ref": "host-frozen-contract", "seal_decision": "CONFIRMED"},
        "observation_specs": specs, "evidence_requirements": requirements,
        "sufficiency_rules": sufficient, "integrity_rules": integrity, "assertions": assertions,
        "resource_budget": {}, "change_scope": {"level": "TASK", "owner": "yanji", "consumers": ["export-gate"]},
        "reproduction_steps": ["Run each frozen check against the exact candidate and retain its independent observations."],
        "cleanup_steps": ["Release owned execution resources; preserve attempts and their first failures."]})


def build_evidence(plan: dict, request: dict, check_id: str, observation: dict) -> dict:
    if not isinstance(observation, dict):
        raise ContractError("observation must be an object")
    facts, validity = observation.get("facts"), observation.get("fact_validity")
    if not isinstance(facts, dict) or not isinstance(validity, dict) or type(observation.get("execution_complete")) is not bool:
        raise ContractError("observation needs facts, fact_validity and Boolean execution_complete")
    if any(not isinstance(key, str) for key in facts) or any(not isinstance(key, str) for key in validity):
        raise ContractError("observation fact names must be strings")
    # Keep each top-level fact only when its validity flag is True.
    # An unusable fact must not erase a usable counterexample beside it.
    projected = {key: copy.deepcopy(value) for key, value in facts.items() if validity.get(key) is True}
    spec = next((item for item in plan["observation_specs"] if item["id"] == _id("spec-", check_id)), None)
    if spec is None:
        raise ContractError("observation check is not declared in the frozen plan")
    return {"schema_version": "0.1", "evidence_type": spec["evidence_type"], "source": "yanji-observer/1",
        "captured_at": request["created_at"], "facts": projected,
        "metadata": {"veritrail_observation": {"schema_version": "0.1",
            "canonicalization_profile": "veritrail-json-c14n/1", "plan_digest": plan["seal"]["digest"],
            "observation_spec_digest": observation_spec_digest(spec), "request_seal_digest": sha256_json(request),
            "collection_session_id": request["attempt_id"], "collector_role": "yanji-adapter-host",
            "coverage": "COMPLETE" if observation["execution_complete"] else "PARTIAL",
            "normalization_semantics_version": "yanji-fact-validity/1", "facts_digest": sha256_json(projected)}}}


@dataclass(frozen=True)
class ReportTarget:
    """Identify one evaluation, even when several deliveries use the same attempt."""

    directory: Path
    acceptance_id: str


def evaluate(contract: dict, request: dict, observations: dict, output: Path | ReportTarget | None = None) -> dict:
    """Rerun the checks from the contract and observations, not a saved result.

    If output is set, write a new M report there; otherwise keep it in memory.
    The per-requirement results describe that same M run. They are not a second
    independent check.
    """
    contract = validate_contract(contract)
    plan = make_plan(contract, request)
    check_ids = {check["id"] for check in contract["checks"]}
    if not isinstance(observations, dict) or set(observations) - check_ids:
        raise ContractError("observations must be keyed only by declared check IDs")
    imported = [import_evidence_document(build_evidence(plan, request, check["id"], observations[check["id"]]),
                                        _id("check-", check["id"]) + ".json")
                for check in contract["checks"] if check["id"] in observations]
    if not observations:
        execution_status = "PLANNED"
    elif set(observations) == check_ids and all(item["execution_complete"] for item in observations.values()):
        execution_status = "COMPLETED"
    else:
        execution_status = "ERROR"
    if output is None:
        decision = evaluate_acceptance(plan, imported, execution_status)
    else:
        target = (output if isinstance(output, ReportTarget)
                  else ReportTarget(Path(output), _id("attempt-", request["attempt_id"])))
        decision = create_acceptance_bundle_from_imported(plan=plan, imported_evidence=imported,
            output=target.directory, acceptance_id=target.acceptance_id, execution_status=execution_status)
    rule_results = {row["id"]: row for row in decision["rule_results"]}
    ledger = []
    obligations = contract["obligations"] + compiled_obligations(contract, request)
    for obligation in obligations:
        rule_id = _id("obligation-", obligation["id"])
        if rule_id not in rule_results:
            raise RuntimeError("M decision omitted a frozen obligation")
        result = copy.deepcopy(rule_results[rule_id])
        row = {"id": obligation["id"], "kind": obligation["kind"], "statement": obligation["statement"],
               "status": result["status"], "rule_result": result}
        if "method" in obligation:
            row["method"] = copy.deepcopy(obligation["method"])
        ledger.append(row)
    unresolved = [row["id"] for row in ledger if row["status"] not in ("PASS", "FAIL")]
    feedback = [{"obligation_id": row["id"], "status": row["status"],
                 "message": row["rule_result"]["explanation"]} for row in ledger if row["status"] != "PASS"]
    return {"m_verdict": decision["verdict"], "execution_status": execution_status, "plan": plan,
            "ledger": ledger, "feedback": feedback, "reasons": copy.deepcopy(decision["reasons"]),
            "coverage": {"denominator": [row["id"] for row in obligations],
                         "expected": len(obligations), "evaluated": len(ledger) - len(unresolved),
                         "unresolved": unresolved, "complete": not unresolved},
            "method": method_report(contract, ledger, decision,
                                    {check["id"]: rule_results[_id("complete-", check["id"])]["status"] == "PASS"
                                     for check in contract["checks"]})}
