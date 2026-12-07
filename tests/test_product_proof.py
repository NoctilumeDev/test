import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from yanji.contract import ContractError, contract_digest, validate_contract
from yanji import proof


def contract():
    return {"schema_version": 1, "id": "transfer", "version": 1,
        "goal": "Both independent observations agree on one closed transfer",
        "scope": "One frozen candidate and two declared observations",
        "assumptions": ["The independently selected adapters are trusted"],
        "exclusions": ["Unstated requirements"], "controls": ["Same candidate"], "open_questions": [],
        "artifact": {"entrypoint": "candidate.py"},
        "checks": [{"id": "left", "adapter": {"kind": "builtin", "domain": "ledger"}},
                   {"id": "right", "adapter": {"kind": "builtin", "domain": "distributed"}}],
        "obligations": [
            {"id": "safe", "kind": "invariant", "statement": "No duplicate transfer",
             "left": {"check": "left", "path": "/facts/safe"}, "operator": "eq", "right": True},
            {"id": "closed", "kind": "closure", "statement": "Transfer closes",
             "left": {"check": "left", "path": "/facts/closed"}, "operator": "eq", "right": True},
            {"id": "same-amount", "kind": "relation", "statement": "Source and receiver amount agree",
             "left": {"check": "left", "path": "/facts/amount"}, "operator": "eq",
             "right": {"check": "right", "path": "/facts/amount"}}]}


def request(value):
    return {"task_id": "task-001", "attempt_id": "attempt-001", "candidate_sha256": "a" * 64,
            "contract_sha256": contract_digest(value), "tools_sha256": "b" * 64,
            "created_at": "2026-12-07T00:00:00Z"}


def observations():
    return {"left": {"facts": {"safe": True, "closed": True, "amount": 125},
                     "fact_validity": {"safe": True, "closed": True, "amount": True}, "execution_complete": True},
            "right": {"facts": {"amount": 125}, "fact_validity": {"amount": True}, "execution_complete": True}}


class ProductContractTests(unittest.TestCase):
    def test_validated_contract_is_copy_owned_without_semantic_rewrite(self):
        value = contract()
        validated = validate_contract(value)
        self.assertEqual(value, validated)
        validated["obligations"].pop()
        self.assertEqual(3, len(value["obligations"]))

    def test_missing_duplicate_unknown_and_empty_denominators_are_rejected(self):
        mutations = {
            "missing-goal": lambda c: c.pop("goal"),
            "empty-denominator": lambda c: c.update(obligations=[]),
            "duplicate-obligation": lambda c: c["obligations"].append(copy.deepcopy(c["obligations"][0])),
            "duplicate-check": lambda c: c["checks"].append(copy.deepcopy(c["checks"][0])),
            "bad-reference": lambda c: c["obligations"][2]["right"].update(check="undeclared"),
            "unused-check": lambda c: c["checks"].append({"id": "unused", "adapter": {"kind": "builtin", "domain": "compiler"}}),
            "no-closure": lambda c: c["obligations"][1].update(kind="invariant"),
            "no-invariant": lambda c: c["obligations"][0].update(kind="closure"),
            "escaped-artifact": lambda c: c["artifact"].update(entrypoint="../candidate.py"),
            "absolute-artifact": lambda c: c["artifact"].update(entrypoint="C:/candidate.py"),
            "malformed-pointer": lambda c: c["obligations"][0]["left"].update(path="/facts/~2invalid"),
            "non-fact-pointer": lambda c: c["obligations"][0]["left"].update(path="/metadata/status"),
        }
        for name, mutation in mutations.items():
            with self.subTest(name=name):
                value = contract(); mutation(value)
                with self.assertRaises(ContractError):
                    validate_contract(value)

    def test_exists_and_floating_point_literals_have_explicit_errors(self):
        value = contract(); value["obligations"][0]["operator"] = "exists"
        with self.assertRaisesRegex(ContractError, "presence Boolean"):
            validate_contract(value)
        value = contract(); value["obligations"][0]["right"] = 1.5
        with self.assertRaisesRegex(ContractError, "floating-point"):
            validate_contract(value)

    def test_command_pack_requires_absolute_authority_and_bounded_integer_timeout(self):
        value = contract()
        adapter = {"kind": "command", "pack": str(Path("operator-pack").resolve()), "argv": [], "timeout_seconds": 60}
        value["checks"][0]["adapter"] = adapter
        validate_contract(value)
        for timeout in (True, 0, 86401):
            adapter["timeout_seconds"] = timeout
            with self.assertRaisesRegex(ContractError, "timeout_seconds"):
                validate_contract(value)
        adapter["timeout_seconds"] = 60; adapter["pack"] = "relative/pack"
        with self.assertRaisesRegex(ContractError, "absolute"):
            validate_contract(value)

    def test_open_questions_block_plan_and_evaluation(self):
        value = contract(); value["open_questions"] = ["Which outcome is authoritative?"]
        validate_contract(value)
        with self.assertRaisesRegex(ContractError, "open_questions"):
            proof.make_plan(value, request(value))
        with self.assertRaisesRegex(ContractError, "open_questions"):
            proof.evaluate(value, request(value), observations())

    def test_contract_change_cannot_reuse_request_binding(self):
        value = contract(); frozen = request(value)
        value["obligations"].pop()
        value["checks"].pop()
        with self.assertRaisesRegex(ContractError, "frozen request digest"):
            proof.make_plan(value, frozen)

    def test_short_and_max_length_ids_remain_M_compatible(self):
        value = contract(); value["id"] = "x"
        value["obligations"][0]["id"] = "z" * 64
        plan = proof.make_plan(value, request(value))
        self.assertTrue(all(2 <= len(row["id"]) <= 64 for row in plan["assertions"]))


class ProductProofTests(unittest.TestCase):
    def test_multiple_checks_and_relation_produce_one_M_decision(self):
        value = contract()
        with patch.object(proof, "evaluate_acceptance", wraps=proof.evaluate_acceptance) as run:
            result = proof.evaluate(value, request(value), observations())
        self.assertEqual(1, run.call_count)
        self.assertEqual("PASS", result["m_verdict"])
        self.assertEqual("COMPLETED", result["execution_status"])
        self.assertEqual(["safe", "closed", "same-amount"], result["coverage"]["denominator"])
        self.assertEqual(3, result["coverage"]["evaluated"])

    def test_missing_check_preserves_denominator_and_is_pending(self):
        value = contract(); source = observations(); source.pop("right")
        result = proof.evaluate(value, request(value), source)
        self.assertEqual("PENDING", result["m_verdict"])
        self.assertEqual(3, len(result["ledger"]))
        self.assertEqual(["same-amount"], result["coverage"]["unresolved"])
        self.assertEqual("PENDING", proof.evaluate(value, request(value), {})["m_verdict"])

    def test_invalid_boolean_is_missing_not_false(self):
        value = contract(); source = observations()
        source["left"]["facts"]["safe"] = False
        source["left"]["fact_validity"]["safe"] = False
        result = proof.evaluate(value, request(value), source)
        self.assertEqual("PENDING", result["m_verdict"])
        self.assertEqual("NOT_EVALUATED", result["ledger"][0]["status"])

    def test_numeric_facts_require_exact_true_validity_on_both_sides(self):
        for side, flag in (("left", False), ("right", False), ("right", 1), ("left", None)):
            with self.subTest(side=side, flag=flag):
                value = contract(); source = observations()
                source[side]["fact_validity"]["amount"] = flag
                self.assertEqual("PENDING", proof.evaluate(value, request(value), source)["m_verdict"])

    def test_effective_counterexample_survives_invalid_sibling_missing_check_and_tool_error(self):
        value = contract(); source = observations()
        source.pop("right")
        source["left"]["facts"]["safe"] = False
        source["left"]["fact_validity"]["closed"] = False
        source["left"]["execution_complete"] = False
        result = proof.evaluate(value, request(value), source)
        self.assertEqual("FAIL", result["m_verdict"])
        self.assertEqual("ERROR", result["execution_status"])
        self.assertEqual("FAIL", result["ledger"][0]["status"])

    def test_cross_check_relation_is_evaluated_from_actual_operands(self):
        value = contract(); source = observations(); source["right"]["facts"]["amount"] = 126
        result = proof.evaluate(value, request(value), source)
        self.assertEqual("FAIL", result["m_verdict"])
        self.assertEqual(125, result["ledger"][2]["rule_result"]["left"]["value"])
        self.assertEqual(126, result["ledger"][2]["rule_result"]["right"]["value"])

    def test_integrity_failure_takes_precedence_over_valid_counterexample(self):
        value = contract(); source = observations(); source["left"]["facts"]["safe"] = False
        original = proof.build_evidence
        def wrong_attempt(*args, **kwargs):
            document = original(*args, **kwargs)
            document["metadata"]["veritrail_observation"]["collection_session_id"] = "foreign-attempt"
            return document
        with patch.object(proof, "build_evidence", side_effect=wrong_attempt):
            result = proof.evaluate(value, request(value), source)
        self.assertEqual("INCONCLUSIVE", result["m_verdict"])

    def test_preconditions_are_global_sufficiency_not_blanket_fact_erasure(self):
        value = contract()
        value["obligations"].append({"id": "environment", "kind": "precondition", "statement": "Required environment reached",
            "left": {"check": "left", "path": "/facts/environment"}, "operator": "eq", "right": True})
        source = observations(); source["left"]["facts"]["environment"] = False
        source["left"]["fact_validity"]["environment"] = True
        self.assertEqual("PENDING", proof.evaluate(value, request(value), source)["m_verdict"])
        source["left"]["facts"]["safe"] = False
        self.assertEqual("FAIL", proof.evaluate(value, request(value), source)["m_verdict"])

    def test_recompute_ignores_mutated_ledger_and_reuses_frozen_evidence_time(self):
        value = contract(); frozen = request(value); source = observations()
        first = proof.evaluate(value, frozen, source)
        expected_ledger = copy.deepcopy(first["ledger"])
        first["ledger"].clear(); first["coverage"]["denominator"].clear(); first["m_verdict"] = "FAIL"
        second = proof.evaluate(value, frozen, source)
        self.assertEqual("PASS", second["m_verdict"])
        self.assertEqual(expected_ledger, second["ledger"])
        plan = second["plan"]
        self.assertEqual(proof.build_evidence(plan, frozen, "left", source["left"]),
                         proof.build_evidence(plan, frozen, "left", source["left"]))

    def test_bundle_contains_both_evidence_documents_and_refuses_overwrite(self):
        value = contract()
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "acceptance"
            result = proof.evaluate(value, request(value), observations(), output)
            report = json.loads((output / "acceptance-report.json").read_text(encoding="utf-8"))
            self.assertEqual("PASS", report["verdict"])
            self.assertEqual(2, len(report["evidence"]))
            self.assertEqual(3, len(result["ledger"]))
            with self.assertRaises(Exception):
                proof.evaluate(value, request(value), observations(), output)


class ProductWorkflowBoundaryTests(unittest.TestCase):
    def test_workflow_observer_cannot_upgrade_invalid_numeric_fact_to_pass(self):
        from yanji.workflow import Product
        value = contract()
        value["checks"] = value["checks"][:1]
        value["obligations"] = value["obligations"][:2]
        value["obligations"][0]["right"] = 0
        observed = {"facts": {"safe": 0, "closed": True},
                    "fact_validity": {"safe": False, "closed": True}, "execution_complete": True}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workspace = root / "workspace"; workspace.mkdir()
            (workspace / "candidate.py").write_text("# bounded validity regression fixture\n", encoding="utf-8")
            product = Product(root / "host")
            product.create("invalid-numeric", value, workspace)
            with patch("testlab.ledger.observe", return_value=observed):
                result = product.verify("invalid-numeric")
            self.assertEqual("PENDING", result["m_verdict"])
            self.assertFalse(result["delivery_eligible"])


if __name__ == "__main__":
    unittest.main()
