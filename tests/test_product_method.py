"""Method-kernel tests with explicit facts; real domain collection is separate."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from yanji.contract import ContractError, contract_digest, validate_contract
from yanji import proof


def method_contract(repetitions=2, claims=True):
    experiment = {"id": "replay", "scope": "Two registered request counts on fresh stores",
        "binding": {"candidate": "/candidate_sha256", "attempt": "/attempt_id"},
        "fixed": [{"id": "amount", "path": "/variables/amount", "expected": 7},
                  {"id": "currency", "path": "/variables/currency", "expected": "CNY"}],
        "environment": [{"id": "runtime", "path": "/environment/runtime", "expected": "runtime-v1"},
                        {"id": "tools", "path": "/tools_sha256", "expected": {"request": "tools_sha256"}}],
        "intervention": {"id": "request-count", "path": "/variables/requests", "before": 1, "after": 2},
        "preconditions": [{"id": "execution", "path": "/runtime/exit_code", "expected": 0}],
        "repetitions": repetitions, "trials": [], "order": None}
    for number in range(1, repetitions + 1):
        experiment["trials"].append({"id": f"t{number}",
            "baseline": {"check": "probe", "path": f"/facts/t{number}_baseline"},
            "intervention": {"check": "probe", "path": f"/facts/t{number}_intervention"}})
    hypotheses = []
    for cause, expected_after, positive_path, positive_value in (
        ("duplicate", 14, "/outcome/same_request_rows", 2),
        ("idempotent", 7, "/outcome/deduplicated", True),
    ):
        predictions, positive = [], []
        for number in range(1, repetitions + 1):
            for arm in ("baseline", "intervention"):
                predictions.append({"id": f"t{number}-{arm}", "experiment": "replay", "trial": f"t{number}",
                                    "arm": arm, "path": "/outcome/balance",
                                    "expected": 7 if arm == "baseline" else expected_after})
            positive.append({"id": f"t{number}-mechanism", "experiment": "replay", "trial": f"t{number}",
                             "arm": "intervention", "path": positive_path, "expected": positive_value})
        hypotheses.append({"id": cause, "statement": cause + " within the registered model",
                           "predictions": predictions, "positive_evidence": positive})
    return {"schema_version": 2, "id": "replay-diagnosis", "version": 1,
        "goal": "Investigate one replay mechanism within a frozen finite model", "scope": "Registered facts only",
        "assumptions": ["Independent observer facts are accurate"], "exclusions": ["Unregistered causes"],
        "controls": ["Text alone confers no qualification"], "open_questions": [],
        "artifact": {"entrypoint": "candidate.py"},
        "checks": [{"id": "probe", "adapter": {"kind": "builtin", "domain": "ledger"}}],
        "obligations": [{"id": "safety", "kind": "invariant", "statement": "Independent business invariant",
                         "left": {"check": "probe", "path": "/facts/safe"}, "operator": "eq", "right": True},
                        {"id": "closure", "kind": "closure", "statement": "Independent business closure",
                         "left": {"check": "probe", "path": "/facts/closed"}, "operator": "eq", "right": True}],
        "experiments": [experiment],
        "diagnoses": [{"id": "reason", "scope": "Duplicate versus idempotent among registered hypotheses",
                       "experiments": ["replay"], "hypotheses": hypotheses}],
        "claims": [{"id": "duplicate-explains", "diagnosis": "reason", "hypothesis": "duplicate",
                    "refutations": [{"hypothesis": "idempotent", "prediction": "t1-intervention"}]}] if claims else []}


def method_request(contract):
    return {"task_id": "method-task", "attempt_id": "method-attempt", "candidate_sha256": "a" * 64,
            "contract_sha256": contract_digest(contract), "tools_sha256": "b" * 64,
            "created_at": "2026-12-08T00:00:00Z"}


def method_observations(repetitions=2):
    facts = {"safe": True, "closed": True}
    for number in range(1, repetitions + 1):
        for arm in ("baseline", "intervention"):
            changed = arm == "intervention"
            facts[f"t{number}_{arm}"] = {"candidate_sha256": "a" * 64, "attempt_id": "method-attempt",
                "tools_sha256": "b" * 64, "variables": {"amount": 7, "currency": "CNY", "requests": 2 if changed else 1},
                "environment": {"runtime": "runtime-v1"}, "runtime": {"exit_code": 0},
                "ordinal": 2 * (number - 1) + (1 if changed else 0),
                "outcome": {"balance": 14 if changed else 7, "same_request_rows": 2 if changed else 1,
                            "deduplicated": False}}
    return {"probe": {"facts": facts, "fact_validity": {key: True for key in facts}, "execution_complete": True}}


class ProductMethodTests(unittest.TestCase):
    def evaluate(self, contract=None, observations=None):
        contract = contract or method_contract()
        return proof.evaluate(contract, method_request(contract), observations or method_observations())

    def test_registered_controls_predictions_mechanism_and_claim_share_one_M(self):
        result = self.evaluate()
        self.assertEqual("PASS", result["m_verdict"])
        self.assertTrue(result["method"]["experimental_qualification"])
        self.assertEqual("SUPPORTED", result["method"]["diagnoses"][0]["status"])
        self.assertEqual("SUPPORTED", result["method"]["claims"][0]["status"])
        self.assertEqual(["SUPPORTED", "REFUTED"], [h["status"] for h in result["method"]["diagnoses"][0]["hypotheses"]])
        self.assertGreater(result["coverage"]["expected"], 2)
        self.assertEqual(len(result["ledger"]), result["coverage"]["expected"])
        m_rules = {item["id"] for field in ("sufficiency_rules", "integrity_rules", "assertions")
                   for item in result["plan"][field]}
        self.assertTrue(all(row["rule_result"]["id"] in m_rules for row in result["ledger"]))
        self.assertTrue(any(row["method"].get("role") == "predictions" and row["status"] == "FAIL"
                            for row in result["ledger"] if "method" in row))

    def test_v1_text_controls_are_not_experimental_qualification(self):
        value = method_contract()
        value["schema_version"] = 1
        for name in ("experiments", "diagnoses", "claims"):
            value.pop(name)
        result = self.evaluate(value)
        self.assertEqual("PASS", result["m_verdict"])
        self.assertEqual("metadata-only/1", result["method"]["protocol"])
        self.assertFalse(result["method"]["experimental_qualification"])
        self.assertEqual(2, result["coverage"]["expected"])

    def test_confounding_unreached_treatment_stale_identity_and_invalid_baseline_block_causality(self):
        mutations = {
            "two-variables": lambda f: f["t1_intervention"]["variables"].update(amount=8),
            "environment": lambda f: f["t1_intervention"]["environment"].update(runtime="another-runtime"),
            "not-injected": lambda f: f["t1_intervention"]["variables"].update(requests=1),
            "candidate-version": lambda f: f["t1_intervention"].update(candidate_sha256="c" * 64),
            "old-attempt": lambda f: f["t2_intervention"].update(attempt_id="old-attempt"),
            "tool-version": lambda f: f["t2_baseline"].update(tools_sha256="c" * 64),
            "failed-baseline": lambda f: f["t1_baseline"]["runtime"].update(exit_code=1),
        }
        for name, mutation in mutations.items():
            with self.subTest(name=name):
                observations = method_observations()
                mutation(observations["probe"]["facts"])
                result = self.evaluate(observations=observations)
                self.assertNotEqual("PASS", result["m_verdict"])
                self.assertFalse(result["method"]["experimental_qualification"])
                self.assertEqual("UNKNOWN", result["method"]["diagnoses"][0]["status"])
                self.assertEqual("UNKNOWN", result["method"]["claims"][0]["status"])

    def test_missing_trial_or_invalid_arm_retains_full_denominator(self):
        original = self.evaluate()
        for mode in ("missing", "invalid"):
            observed = method_observations()
            if mode == "missing":
                observed["probe"]["facts"].pop("t2_intervention")
            else:
                observed["probe"]["fact_validity"]["t2_intervention"] = False
            result = self.evaluate(observations=observed)
            self.assertEqual("PENDING", result["m_verdict"])
            self.assertEqual(original["coverage"]["denominator"], result["coverage"]["denominator"])
            self.assertTrue(result["coverage"]["unresolved"])
            self.assertEqual("UNKNOWN", result["method"]["claims"][0]["status"])

    def test_incomplete_observer_cannot_leave_method_qualified_despite_matching_values(self):
        observed = method_observations()
        observed["probe"]["execution_complete"] = False
        result = self.evaluate(observations=observed)
        self.assertEqual("PENDING", result["m_verdict"])
        self.assertFalse(result["method"]["experimental_qualification"])
        self.assertEqual("UNKNOWN", result["method"]["claims"][0]["status"])
        self.assertIn("CHECK_INCOMPLETE:probe", result["method"]["experiments"][0]["qualification_blockers"])

    def test_last_remaining_hypothesis_without_positive_evidence_stays_unknown(self):
        observed = method_observations()
        observed["probe"]["facts"]["t1_intervention"]["outcome"].pop("same_request_rows")
        result = self.evaluate(observations=observed)
        hypotheses = result["method"]["diagnoses"][0]["hypotheses"]
        self.assertEqual(["UNKNOWN", "REFUTED"], [row["status"] for row in hypotheses])
        self.assertEqual("PENDING", result["m_verdict"])
        self.assertEqual("UNKNOWN", result["method"]["claims"][0]["status"])

    def test_repair_success_does_not_confirm_original_root_cause(self):
        observed = method_observations()
        for arm, facts in observed["probe"]["facts"].items():
            if isinstance(facts, dict) and arm.endswith("intervention"):
                facts["outcome"].update(balance=7, same_request_rows=1, deduplicated=True)
        result = self.evaluate(observations=observed)
        self.assertEqual("FAIL", result["m_verdict"])
        self.assertEqual("REFUTED", result["method"]["claims"][0]["status"])
        self.assertEqual(["idempotent"], result["method"]["diagnoses"][0]["supported_hypotheses"])

    def test_compatible_hypotheses_remain_ambiguous_and_cannot_satisfy_unique_claim(self):
        value = method_contract(claims=False)
        alternative = value["diagnoses"][0]["hypotheses"][1]
        for row in alternative["predictions"]:
            if row["arm"] == "intervention":
                row["expected"] = 14
        for row in alternative["positive_evidence"]:
            row["expected"] = False
        result = self.evaluate(value)
        self.assertEqual("AMBIGUOUS", result["method"]["diagnoses"][0]["status"])
        self.assertEqual("PASS", result["m_verdict"])  # investigation complete; no causal claim requested
        value["claims"] = method_contract()["claims"]
        result = self.evaluate(value)
        self.assertEqual("AMBIGUOUS", result["method"]["diagnoses"][0]["status"])
        self.assertEqual("FAIL", result["m_verdict"])
        self.assertNotEqual("SUPPORTED", result["method"]["claims"][0]["status"])

    def test_all_registered_hypotheses_refuted_does_not_invent_a_new_cause(self):
        value = method_contract(claims=False)
        observed = method_observations()
        for name, facts in observed["probe"]["facts"].items():
            if isinstance(facts, dict) and name.endswith("intervention"):
                facts["outcome"]["balance"] = 21
        result = self.evaluate(value, observed)
        self.assertEqual("REFUTED", result["method"]["diagnoses"][0]["status"])
        self.assertEqual([], result["method"]["diagnoses"][0]["supported_hypotheses"])

    def test_registered_order_is_checked_but_unregistered_order_is_not_claimed(self):
        value = method_contract()
        experiment = value["experiments"][0]
        experiment["order"] = {"path": "/ordinal", "sequence": [f"t{n}.{arm}" for n in (1, 2) for arm in ("baseline", "intervention")]}
        self.assertEqual("PASS", self.evaluate(value)["m_verdict"])
        observed = method_observations()
        observed["probe"]["facts"]["t2_intervention"]["ordinal"] = 0
        result = self.evaluate(value, observed)
        self.assertNotEqual("PASS", result["m_verdict"])
        self.assertEqual("UNKNOWN", result["method"]["claims"][0]["status"])
        self.assertFalse(self.evaluate()["method"]["experiments"][0]["order_checked"])

    def test_valid_business_counterexample_is_not_erased_by_experimental_missingness(self):
        observed = method_observations()
        observed["probe"]["facts"]["safe"] = False
        observed["probe"]["facts"].pop("t1_baseline")
        result = self.evaluate(observations=observed)
        self.assertEqual("FAIL", result["m_verdict"])
        self.assertEqual("FAIL", result["ledger"][0]["status"])
        self.assertEqual("UNKNOWN", result["method"]["claims"][0]["status"])

    def test_invalid_registration_is_rejected_before_any_observation(self):
        changes = {
            "same-treatment": lambda c: c["experiments"][0]["intervention"].update(after=1),
            "changed-denominator": lambda c: c["experiments"][0].update(repetitions=1),
            "reuse-arm": lambda c: c["experiments"][0]["trials"][1].update(baseline=c["experiments"][0]["trials"][0]["baseline"]),
            "omit-bad-prediction": lambda c: c["diagnoses"][0]["hypotheses"][0]["predictions"].pop(),
            "no-positive-evidence": lambda c: c["diagnoses"][0]["hypotheses"][0].update(positive_evidence=[]),
            "renamed-prediction": lambda c: c["diagnoses"][0]["hypotheses"][0]["positive_evidence"][0].update(path="/outcome/balance"),
            "wrapped-prediction": lambda c: c["diagnoses"][0]["hypotheses"][0]["positive_evidence"][0].update(path="/outcome"),
            "injection-as-mechanism": lambda c: c["diagnoses"][0]["hypotheses"][0]["positive_evidence"][0].update(path="/variables/requests"),
            "no-refutation-witness": lambda c: c["claims"][0].update(refutations=[]),
        }
        for name, change in changes.items():
            with self.subTest(name=name):
                value = method_contract()
                change(value)
                with self.assertRaises(ContractError):
                    validate_contract(value)

    def test_frozen_request_rejects_posthoc_trial_or_claim_rewrite(self):
        value = method_contract()
        request = method_request(value)
        value["claims"] = []
        with self.assertRaisesRegex(ContractError, "frozen request"):
            proof.evaluate(value, request, method_observations())

    def test_retained_M_bundle_contains_the_same_method_denominator(self):
        value = method_contract()
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "bundle"
            result = proof.evaluate(value, method_request(value), method_observations(), output)
            decision = json.loads((output / "acceptance-report.json").read_text())
            self.assertEqual("PASS", decision["verdict"])
            self.assertTrue(all(row["rule_result"] in decision["rule_results"] for row in result["ledger"]))


if __name__ == "__main__":
    unittest.main()
