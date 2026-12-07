"""Compile preregistered experiments and bounded claims into the existing M plan.

This module does not run a second verdict engine. Its reports classify the rule
results returned by M; it never accepts an agent's ``controls_ok`` declaration.
"""
from __future__ import annotations

import copy
import re

from veritrail.canonical import sha256_json

from .contract import ContractError, _identifier, _json, _object, _operand, _text


REQUEST_FIELDS = {"candidate_sha256", "tools_sha256", "attempt_id"}
ARMS = ("baseline", "intervention")


def _pointer(value: object, label: str) -> None:
    if not isinstance(value, str) or not value.startswith("/") or re.search(r"~(?:[^01]|$)", value):
        raise ContractError(label + " must be a relative-to-arm RFC 6901 pointer beginning with /")


def _expected(value: object, label: str) -> None:
    _json(value, label)
    if isinstance(value, dict):
        if set(value) == {"request"}:
            if not isinstance(value["request"], str) or value["request"] not in REQUEST_FIELDS:
                raise ContractError(label + " has an unsupported request binding")
        elif set(value) in ({"check", "path"}, {"requirement_id", "path"}):
            raise ContractError(label + " uses a reserved operand shape")


def _list(value: object, label: str, *, nonempty: bool = True) -> list:
    if not isinstance(value, list) or (nonempty and not value):
        raise ContractError(label + " must be " + ("a nonempty" if nonempty else "a") + " list")
    return value


def _unique(items: list, label: str) -> None:
    ids = []
    for item in items:
        if not isinstance(item, dict):
            raise ContractError(label + " entries must be objects")
        _identifier(item.get("id"), label + ".id")
        ids.append(item["id"])
    if len(set(ids)) != len(ids):
        raise ContractError(label + " has duplicate IDs")


def _binding_fields(experiment: dict) -> set[str]:
    values = {experiment["binding"]["candidate"], experiment["binding"]["attempt"],
              experiment["intervention"]["path"]}
    values.update(item["path"] for field in ("fixed", "environment", "preconditions")
                  for item in experiment[field])
    if experiment["order"] is not None:
        values.add(experiment["order"]["path"])
    return values


def _overlapping_pointer(first: str, second: str) -> bool:
    return first == second or first.startswith(second + "/") or second.startswith(first + "/")


def _arm_operand(experiment: dict, trial: str, arm: str, path: str) -> dict:
    coordinate = next(item for item in experiment["trials"] if item["id"] == trial)[arm]
    return {"check": coordinate["check"], "path": coordinate["path"] + path}


def validate_method(contract: dict) -> set[str]:
    """Validate explicit v2 registration and return referenced check IDs."""
    if contract["schema_version"] == 1:
        return set()
    check_ids = {check["id"] for check in contract["checks"]}
    experiments = _list(contract["experiments"], "experiments")
    diagnoses = _list(contract["diagnoses"], "diagnoses", nonempty=False)
    claims = _list(contract["claims"], "claims", nonempty=False)
    for items, name in ((experiments, "experiments"), (diagnoses, "diagnoses"), (claims, "claims")):
        _unique(items, name)
    if any(item["id"].startswith("method-") for item in contract["obligations"]):
        raise ContractError("method- obligation IDs are reserved for compiled v2 rules")
    referenced, used_arms = set(), set()
    for experiment in experiments:
        _object(experiment, {"id", "scope", "binding", "fixed", "environment", "intervention",
                             "preconditions", "repetitions", "trials", "order"}, "experiment")
        _text(experiment["scope"], "experiment.scope")
        _object(experiment["binding"], {"candidate", "attempt"}, "experiment.binding")
        for field, path in experiment["binding"].items():
            _pointer(path, "experiment.binding." + field)
        controlled_paths = list(experiment["binding"].values())
        for field in ("fixed", "environment", "preconditions"):
            rows = _list(experiment[field], "experiment." + field)
            _unique(rows, "experiment." + field)
            for row in rows:
                _object(row, {"id", "path", "expected"}, "experiment." + field)
                _pointer(row["path"], "experiment." + field + ".path")
                _expected(row["expected"], "experiment." + field + ".expected")
                controlled_paths.append(row["path"])
        intervention = experiment["intervention"]
        _object(intervention, {"id", "path", "before", "after"}, "experiment.intervention")
        _identifier(intervention["id"], "experiment.intervention.id")
        _pointer(intervention["path"], "experiment.intervention.path")
        for field in ("before", "after"):
            _expected(intervention[field], "experiment.intervention." + field)
        if sha256_json(intervention["before"]) == sha256_json(intervention["after"]):
            raise ContractError("intervention must preregister different before/after values")
        controlled_paths.append(intervention["path"])
        if any(_overlapping_pointer(first, second) for index, first in enumerate(controlled_paths)
               for second in controlled_paths[index + 1:]):
            raise ContractError("experimental control/binding paths must not overlap")
        trials = _list(experiment["trials"], "experiment.trials")
        _unique(trials, "experiment.trials")
        if type(experiment["repetitions"]) is not int or not 1 <= experiment["repetitions"] <= 100 \
                or experiment["repetitions"] != len(trials):
            raise ContractError("experiment.repetitions must equal the frozen trial count, between 1 and 100")
        for trial in trials:
            _object(trial, {"id", "baseline", "intervention"}, "experiment.trial")
            for arm in ARMS:
                reference = trial[arm]
                referenced.add(_operand(reference, check_ids, "experiment.trial." + arm))
                key = (reference["check"], reference["path"])
                if any(key[0] == other[0] and _overlapping_pointer(key[1], other[1]) for other in used_arms):
                    raise ContractError("trial arms cannot reuse overlapping observations as independent repetitions")
                used_arms.add(key)
        order = experiment["order"]
        if order is not None:
            _object(order, {"path", "sequence"}, "experiment.order")
            _pointer(order["path"], "experiment.order.path")
            if any(_overlapping_pointer(order["path"], path) for path in controlled_paths):
                raise ContractError("order path must be distinct from experimental controls")
            sequence = _list(order["sequence"], "experiment.order.sequence")
            expected = {trial["id"] + "." + arm for trial in trials for arm in ARMS}
            if any(not isinstance(item, str) for item in sequence) or len(sequence) != len(expected) \
                    or set(sequence) != expected:
                raise ContractError("order.sequence must name every frozen trial arm exactly once")
    experiment_map = {item["id"]: item for item in experiments}
    for diagnosis in diagnoses:
        _object(diagnosis, {"id", "scope", "experiments", "hypotheses"}, "diagnosis")
        _text(diagnosis["scope"], "diagnosis.scope")
        selected = _list(diagnosis["experiments"], "diagnosis.experiments")
        if any(not isinstance(key, str) or key not in experiment_map for key in selected) \
                or len(set(selected)) != len(selected):
            raise ContractError("diagnosis must reference unique registered experiments")
        hypotheses = _list(diagnosis["hypotheses"], "diagnosis.hypotheses")
        _unique(hypotheses, "diagnosis.hypotheses")
        for hypothesis in hypotheses:
            _object(hypothesis, {"id", "statement", "predictions", "positive_evidence"}, "hypothesis")
            _text(hypothesis["statement"], "hypothesis.statement")
            predicate_coordinates = {}
            for field in ("predictions", "positive_evidence"):
                predicates = _list(hypothesis[field], "hypothesis." + field)
                _unique(predicates, "hypothesis." + field)
                coordinates = set()
                for predicate in predicates:
                    _object(predicate, {"id", "experiment", "trial", "arm", "path", "expected"}, "predicate")
                    experiment_id = predicate["experiment"]
                    if not isinstance(experiment_id, str) or experiment_id not in selected:
                        raise ContractError("predicate must reference an experiment selected by its diagnosis")
                    experiment = experiment_map[experiment_id]
                    if predicate["trial"] not in [trial["id"] for trial in experiment["trials"]] \
                            or predicate["arm"] not in ARMS:
                        raise ContractError("predicate must reference a registered trial and arm")
                    _pointer(predicate["path"], "predicate.path")
                    _expected(predicate["expected"], "predicate.expected")
                    if any(_overlapping_pointer(predicate["path"], path) for path in _binding_fields(experiment)):
                        raise ContractError("predictions/positive evidence must observe outcomes, not restate experimental controls")
                    coordinates.add((experiment_id, predicate["trial"], predicate["arm"], predicate["path"]))
                predicate_coordinates[field] = coordinates
            required_arms = {(key, trial["id"], arm) for key in selected
                             for trial in experiment_map[key]["trials"] for arm in ARMS}
            if {item[:3] for item in predicate_coordinates["predictions"]} != required_arms:
                raise ContractError("each hypothesis must predict every preregistered trial arm")
            required_trials = {item[:2] for item in required_arms}
            positive = predicate_coordinates["positive_evidence"]
            if {item[:2] for item in positive} != required_trials:
                raise ContractError("positive mechanism evidence must cover every preregistered trial")
            if any(first[:3] == second[:3] and _overlapping_pointer(first[3], second[3])
                   for first in positive for second in predicate_coordinates["predictions"]):
                raise ContractError("positive evidence cannot merely rename a prediction at the same observation path")
    diagnosis_map = {item["id"]: item for item in diagnoses}
    for claim in claims:
        _object(claim, {"id", "diagnosis", "hypothesis", "refutations"}, "claim")
        if not isinstance(claim["diagnosis"], str) or claim["diagnosis"] not in diagnosis_map:
            raise ContractError("claim must reference a registered diagnosis")
        hypotheses = {item["id"]: item for item in diagnosis_map[claim["diagnosis"]]["hypotheses"]}
        if not isinstance(claim["hypothesis"], str) or claim["hypothesis"] not in hypotheses:
            raise ContractError("claim must identify its registered hypothesis")
        refutations = _list(claim["refutations"], "claim.refutations", nonempty=False)
        alternatives = []
        for refutation in refutations:
            _object(refutation, {"hypothesis", "prediction"}, "claim.refutation")
            alternative = refutation["hypothesis"]
            if not isinstance(alternative, str) or alternative not in hypotheses or alternative == claim["hypothesis"]:
                raise ContractError("claim.refutation must identify an alternative registered hypothesis")
            if refutation["prediction"] not in [item["id"] for item in hypotheses[alternative]["predictions"]]:
                raise ContractError("claim.refutation must identify a preregistered alternative prediction")
            alternatives.append(alternative)
        if set(alternatives) != set(hypotheses) - {claim["hypothesis"]} or len(alternatives) != len(set(alternatives)):
            raise ContractError("claim needs exactly one preregistered discriminating prediction for every alternative")
    return referenced


def _resolve(value: object, request: dict) -> object:
    if isinstance(value, dict) and set(value) == {"request"}:
        return copy.deepcopy(request[value["request"]])
    return copy.deepcopy(value)


def compiled_obligations(contract: dict, request: dict) -> list[dict]:
    if contract["schema_version"] == 1:
        return []
    rows = []

    def add(role: str, coordinates: list[str], left: dict, expected: object, metadata: dict,
            *, operator: str = "eq", hard: bool = False) -> None:
        identifier = "method-" + sha256_json([role, *coordinates])[:40]
        rows.append({"id": identifier, "kind": "precondition" if role in ("experiment", "measurement") else "relation",
                     "statement": role + ": " + " / ".join(coordinates), "left": left,
                     "operator": operator, "right": _resolve(expected, request),
                     "severity": "HARD" if hard else "OBSERVATION",
                     "method": {"role": role, **metadata}})

    experiments = {item["id"]: item for item in contract["experiments"]}
    for key, experiment in experiments.items():
        change = experiment["intervention"]
        if sha256_json(_resolve(change["before"], request)) == sha256_json(_resolve(change["after"], request)):
            raise ContractError("intervention before/after resolve to the same value in this frozen request")
        for trial in experiment["trials"]:
            for arm in ARMS:
                base = [key, trial["id"], arm]
                metadata = {"experiment": key, "trial": trial["id"], "arm": arm}
                for binding, request_field in (("candidate", "candidate_sha256"), ("attempt", "attempt_id")):
                    add("experiment", base + ["binding", binding],
                        _arm_operand(experiment, trial["id"], arm, experiment["binding"][binding]),
                        {"request": request_field}, metadata)
                for field in ("fixed", "environment", "preconditions"):
                    for condition in experiment[field]:
                        add("experiment", base + [field, condition["id"]],
                            _arm_operand(experiment, trial["id"], arm, condition["path"]),
                            condition["expected"], metadata)
                change = experiment["intervention"]
                add("experiment", base + ["intervention", change["id"]],
                    _arm_operand(experiment, trial["id"], arm, change["path"]),
                    change["before" if arm == "baseline" else "after"], metadata)
                if experiment["order"] is not None:
                    order = experiment["order"]
                    add("experiment", base + ["order"], _arm_operand(experiment, trial["id"], arm, order["path"]),
                        order["sequence"].index(trial["id"] + "." + arm), metadata)

    def predicate_rule(role: str, diagnosis: dict, hypothesis: dict, predicate: dict,
                       *, claim: str | None = None, operator: str = "eq") -> None:
        experiment = experiments[predicate["experiment"]]
        metadata = {"diagnosis": diagnosis["id"], "hypothesis": hypothesis["id"],
                    "predicate": predicate["id"], "experiment": experiment["id"],
                    "trial": predicate["trial"], "arm": predicate["arm"]}
        coordinates = [diagnosis["id"], hypothesis["id"], predicate["id"]]
        if claim is not None:
            metadata["claim"] = claim
            coordinates.insert(0, claim)
        add(role, coordinates, _arm_operand(experiment, predicate["trial"], predicate["arm"], predicate["path"]),
            predicate["expected"], metadata, operator=operator, hard=claim is not None)
        if claim is None:
            # Reflexivity requires the actual, independently valid value to
            # exist without requiring every competing prediction to be true.
            operand = _arm_operand(experiment, predicate["trial"], predicate["arm"], predicate["path"])
            add("measurement", [role, *coordinates], operand, operand, metadata)

    for diagnosis in contract["diagnoses"]:
        for hypothesis in diagnosis["hypotheses"]:
            for field in ("predictions", "positive_evidence"):
                for predicate in hypothesis[field]:
                    predicate_rule(field, diagnosis, hypothesis, predicate)
    diagnoses = {item["id"]: item for item in contract["diagnoses"]}
    for claim in contract["claims"]:
        diagnosis = diagnoses[claim["diagnosis"]]
        hypotheses = {item["id"]: item for item in diagnosis["hypotheses"]}
        target = hypotheses[claim["hypothesis"]]
        for field in ("predictions", "positive_evidence"):
            for predicate in target[field]:
                predicate_rule("claim-" + field, diagnosis, target, predicate, claim=claim["id"])
        for refutation in claim["refutations"]:
            alternative = hypotheses[refutation["hypothesis"]]
            predicate = next(item for item in alternative["predictions"] if item["id"] == refutation["prediction"])
            predicate_rule("claim-refutation", diagnosis, alternative, predicate, claim=claim["id"], operator="ne")
    return rows


def report(contract: dict, ledger: list[dict], decision: dict, check_completion: dict[str, bool]) -> dict:
    """Project qualified conclusions from M rule results, never from raw claims."""
    integrity_valid = decision["verdict"] != "INCONCLUSIVE"
    result = {"protocol": "metadata-only/1" if contract["schema_version"] == 1 else "yanji-method/2",
              "experimental_qualification": False, "experiments": [], "diagnoses": [], "claims": [],
              "evidence_integrity": integrity_valid,
              "limitations": ["Only preregistered variables, trials and hypotheses are examined; unmodelled causes remain outside scope.",
                              "Trusted adapters supply actual measurements; this protocol does not establish their domain adequacy."]}
    if contract["schema_version"] == 1:
        result["limitations"] = ["v1 controls are descriptive metadata; no controlled-experiment or causal-diagnosis qualification is granted."]
        return result
    method_rows = [row for row in ledger if "method" in row]

    def select(**fields: str) -> list[dict]:
        return [copy.deepcopy(row) for row in method_rows if all(row["method"].get(k) == v for k, v in fields.items())]

    def all_pass(rows: list[dict]) -> bool:
        return bool(rows) and all(row["status"] == "PASS" for row in rows)

    qualified = {}
    for experiment in contract["experiments"]:
        rows = select(role="experiment", experiment=experiment["id"])
        checks = {trial[arm]["check"] for trial in experiment["trials"] for arm in ARMS}
        blockers = ([] if integrity_valid else ["M_INTEGRITY_BLOCKED"]) + ["CHECK_INCOMPLETE:" + key
                    for key in sorted(checks) if not check_completion.get(key, False)]
        status = ("UNKNOWN" if blockers else "QUALIFIED" if all_pass(rows)
                  else "UNQUALIFIED" if any(row["status"] == "FAIL" for row in rows) else "UNKNOWN")
        qualified[experiment["id"]] = status == "QUALIFIED"
        result["experiments"].append({"id": experiment["id"], "scope": experiment["scope"], "status": status,
                                      "conditions": rows, "missing": [row["id"] for row in rows if row["status"] not in ("PASS", "FAIL")],
                                      "qualification_blockers": blockers,
                                      "order_checked": experiment["order"] is not None,
                                      "registered_trials": [trial["id"] for trial in experiment["trials"]]})
    result["experimental_qualification"] = bool(qualified) and all(qualified.values())
    diagnoses = {}
    for diagnosis in contract["diagnoses"]:
        fit = all(qualified[key] for key in diagnosis["experiments"])
        hypotheses = []
        for hypothesis in diagnosis["hypotheses"]:
            predictions = select(role="predictions", diagnosis=diagnosis["id"], hypothesis=hypothesis["id"])
            positive = select(role="positive_evidence", diagnosis=diagnosis["id"], hypothesis=hypothesis["id"])
            if not fit:
                status = "UNKNOWN"
            elif any(row["status"] == "FAIL" for row in predictions):
                status = "REFUTED"
            elif all_pass(predictions) and all_pass(positive):
                status = "SUPPORTED"
            else:
                status = "UNKNOWN"
            hypotheses.append({"id": hypothesis["id"], "statement": hypothesis["statement"], "status": status,
                               "predictions": predictions, "positive_evidence": positive})
        supported = [item["id"] for item in hypotheses if item["status"] == "SUPPORTED"]
        unknown = any(item["status"] == "UNKNOWN" for item in hypotheses)
        status = ("AMBIGUOUS" if len(supported) > 1 else "SUPPORTED" if len(supported) == 1 and not unknown
                  else "REFUTED" if not supported and not unknown else "UNKNOWN")
        entry = {"id": diagnosis["id"], "scope": diagnosis["scope"], "status": status,
                 "supported_hypotheses": supported, "hypotheses": hypotheses,
                 "qualification": "bounded registered hypotheses only; not proof of all possible causes"}
        diagnoses[diagnosis["id"]] = (diagnosis, entry)
        result["diagnoses"].append(entry)
    for claim in contract["claims"]:
        diagnosis, entry = diagnoses[claim["diagnosis"]]
        rows = [row for row in method_rows if row["method"].get("claim") == claim["id"]]
        fit = all(qualified[key] for key in diagnosis["experiments"])
        status = ("UNKNOWN" if not fit or any(row["status"] not in ("PASS", "FAIL") for row in rows)
                  else "SUPPORTED" if all_pass(rows) else "REFUTED")
        result["claims"].append({"id": claim["id"], "diagnosis": claim["diagnosis"], "hypothesis": claim["hypothesis"],
                                 "scope": diagnosis["scope"], "status": status, "conditions": copy.deepcopy(rows)})
    return result
