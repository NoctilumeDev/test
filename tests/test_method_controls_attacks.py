"""Independent attacks on revision authority and experimental claim boundaries."""
from __future__ import annotations

import copy
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from yanji import revision
from yanji import proof
from yanji.contract import ContractError, contract_digest, validate_contract
from yanji.workflow import Product


def base_contract(pack: Path) -> dict:
    return {
        "schema_version": 1, "id": "independent-attacks", "version": 1,
        "goal": "Exercise exact revision authorization", "scope": "A bounded fixture",
        "assumptions": ["Trusted independently selected observer"], "exclusions": [],
        "controls": [], "open_questions": [], "artifact": {"entrypoint": "candidate.py"},
        "checks": [{"id": "observer", "adapter": {"kind": "command", "pack": str(pack),
                    "argv": ["{python}", "-I", "{pack}/probe.py", "{response}"],
                    "timeout_seconds": 10}}],
        "obligations": [
            {"id": "safe", "kind": "invariant", "statement": "The chosen Boolean property holds",
             "left": {"check": "observer", "path": "/facts/safe"}, "operator": "eq", "right": True},
            {"id": "closed", "kind": "closure", "statement": "The declared execution completed",
             "left": {"check": "observer", "path": "/facts/closed"}, "operator": "eq", "right": True},
        ],
    }


def decisions_for(proposal: dict) -> list[dict]:
    return [{"change_id": change["change_id"], "action": change["required_action"],
             "reason": "The independent operator reviewed this exact test change."}
            for change in proposal["changes"]]


class RevisionBoundaryAttacks(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="yanji-independent-attacks-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        (self.workspace / "candidate.py").write_text("# revision fixture\n", encoding="utf-8")
        self.pack = self.root / "operator-pack"
        self.pack.mkdir()
        (self.pack / "probe.py").write_text(
            "import json,sys\nfrom pathlib import Path\n"
            "Path(sys.argv[1]).write_text(json.dumps({'facts':{'safe':True,'closed':True},"
            "'fact_validity':{'safe':True,'closed':True},'execution_complete':True}))\n",
            encoding="utf-8")
        self.key = self.root / "operator.key"
        revision.create_operator_key(self.key)
        self.product = Product(self.root / "host")
        self.contract = base_contract(self.pack)
        self.product.create("task", self.contract, self.workspace, revision_key=self.key)

    def next_contract(self):
        contract = copy.deepcopy(self.contract)
        contract["version"] = 2
        return contract

    def test_same_id_json_boolean_to_integer_requires_explicit_obligation_approval(self):
        # Python equality incorrectly treats these pairs as equal. The review
        # denominator must use the contract's JSON semantics, recursively.
        selection = {"identity": {"authorities": {}}}
        for before_value, after_value in ((True, 1), ([True], [1]),
                                           ({"enabled": True}, {"enabled": 1})):
            with self.subTest(before=before_value, after=after_value):
                before = copy.deepcopy(self.contract)
                before["obligations"][0]["right"] = before_value
                after = copy.deepcopy(before)
                after["version"] = 2
                after["obligations"][0]["right"] = after_value
                changes = revision.changes_between(before, after, selection, selection)
                self.assertIn("/obligations/safe", {change["path"] for change in changes})

        changed = self.next_contract()
        changed["obligations"][0]["right"] = 1
        proposal = self.product.propose_revision("task", changed)
        incomplete = [decision for change, decision in zip(proposal["changes"], decisions_for(proposal))
                      if change["path"] != "/obligations/safe"]
        with self.assertRaises(revision.RevisionError):
            revision.authorize(proposal, self.key, incomplete)
        self.assertEqual(1, self.product.store.load("task")["revision"])

    def test_same_pack_path_new_bytes_cannot_hide_in_version_only_approval(self):
        probe = self.pack / "probe.py"
        probe.write_bytes(probe.read_bytes() + b"\n# changed observer bytes, unchanged path\n")
        proposal = self.product.propose_revision("task", self.next_contract())
        authority_changes = [change for change in proposal["changes"] if change["path"] == "/authority_selection"]
        self.assertEqual(1, len(authority_changes))
        self.assertEqual("change_authority", authority_changes[0]["required_action"])
        incomplete = [decision for change, decision in zip(proposal["changes"], decisions_for(proposal))
                      if change["path"] != "/authority_selection"]
        with self.assertRaises(revision.RevisionError):
            revision.authorize(proposal, self.key, incomplete)
        self.assertEqual(1, self.product.store.load("task")["revision"])

    def test_concurrent_store_applications_cannot_both_consume_one_base(self):
        # Exercise the storage boundary directly, without Product.revise's
        # outer lock protecting a storage method that forgot to lock itself.
        proposals = []
        for label in ("first", "second"):
            changed = self.next_contract()
            changed["controls"] = [label]
            proposal = self.product.propose_revision("task", changed)
            authorization = revision.authorize(proposal, self.key, decisions_for(proposal))
            proposals.append((proposal, authorization))
        start = threading.Barrier(2)

        def apply(pair):
            proposal, authorization = pair
            start.wait(timeout=10)
            try:
                self.product.store.revise("task", proposal_id=proposal["proposal_id"],
                                          authorization=authorization, key_path=self.key)
            except revision.RevisionError as error:
                return ("rejected", str(error))
            return ("applied", proposal["proposal_id"])

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(apply, proposals))
        self.assertEqual(["applied", "rejected"], sorted(result[0] for result in results), results)
        state = self.product.store.load("task")
        self.assertEqual(2, state["revision"])
        self.assertEqual(1, len(state["applied_revision_proposals"]))
        self.assertEqual(1, len(state["revision_history"]))


def method_fixture():
    """Independent measurements, not the demonstration's producer/helper code."""
    contract = base_contract(Path(tempfile.gettempdir()) / "unused-operator-pack")
    contract["schema_version"] = 2
    contract["experiments"] = [{
        "id": "contrast", "scope": "One intervention across two declared repetitions",
        "binding": {"candidate": "/subject", "attempt": "/attempt"},
        "fixed": [{"id": "input", "path": "/input", "expected": 7}],
        "environment": [{"id": "runtime", "path": "/runtime", "expected": "fixed-runtime"}],
        "intervention": {"id": "toggle", "path": "/injected", "before": False, "after": True},
        "preconditions": [{"id": "observed", "path": "/observed", "expected": True}],
        "repetitions": 2,
        "trials": [{"id": trial,
                    "baseline": {"check": "observer", "path": "/facts/" + trial + "_baseline"},
                    "intervention": {"check": "observer", "path": "/facts/" + trial + "_intervention"}}
                   for trial in ("first", "second")], "order": None,
    }]

    def predicates(prefix, treatment_result, mechanism=False):
        return [{"id": prefix + "-" + trial + "-" + arm, "experiment": "contrast", "trial": trial,
                 "arm": arm, "path": "/mechanism/path_reached" if mechanism else "/outcome/result",
                 "expected": True if mechanism else treatment_result if arm == "intervention" else 0}
                for trial in ("first", "second") for arm in ("baseline", "intervention")]

    contract["diagnoses"] = [{"id": "cause", "scope": "Only the registered contrast and explanations",
                              "experiments": ["contrast"], "hypotheses": [
        {"id": "target", "statement": "The declared mechanism explains this bounded intervention",
         "predictions": predicates("target", 1), "positive_evidence": predicates("target-positive", 1, True)},
        {"id": "alternative", "statement": "The declared intervention makes no difference",
         "predictions": predicates("alternative", 0), "positive_evidence": predicates("alternative-positive", 0, True)},
    ]}]
    contract["claims"] = [{"id": "bounded-cause", "diagnosis": "cause", "hypothesis": "target",
                           "refutations": [{"hypothesis": "alternative", "prediction": "alternative-first-intervention"}]}]
    request = {"task_id": "independent", "attempt_id": "attempt-current", "candidate_sha256": "a" * 64,
               "tools_sha256": "b" * 64, "contract_sha256": contract_digest(contract),
               "created_at": "2026-01-01T00:00:00Z"}
    facts = {"safe": True, "closed": True}
    for trial in ("first", "second"):
        for arm in ("baseline", "intervention"):
            facts[trial + "_" + arm] = {
                "subject": request["candidate_sha256"], "attempt": request["attempt_id"],
                "input": 7, "runtime": "fixed-runtime", "injected": arm == "intervention", "observed": True,
                "outcome": {"result": 1 if arm == "intervention" else 0},
                "mechanism": {"path_reached": True},
            }
    observations = {"observer": {"facts": facts, "fact_validity": {name: True for name in facts},
                                  "execution_complete": True}}
    return contract, request, observations


class MethodClaimBoundaryAttacks(unittest.TestCase):
    def test_valid_control_supports_only_its_registered_claim(self):
        contract, request, observations = method_fixture()
        result = proof.evaluate(contract, request, observations)
        self.assertEqual("PASS", result["m_verdict"])
        self.assertEqual("SUPPORTED", result["method"]["claims"][0]["status"])
        self.assertIn("registered", result["method"]["diagnoses"][0]["qualification"])

    def test_confounded_or_missing_facts_never_support_cause_even_with_real_business_failure(self):
        for attack in ("second-variable", "missing-mechanism", "old-attempt", "missing-trial", "undelivered-stimulus"):
            with self.subTest(attack=attack):
                contract, request, observations = method_fixture()
                facts = observations["observer"]["facts"]
                facts["safe"] = False  # An independent valid business counterexample must survive.
                if attack == "second-variable":
                    facts["second_intervention"]["input"] = 8
                elif attack == "missing-mechanism":
                    del facts["second_intervention"]["mechanism"]
                elif attack == "old-attempt":
                    facts["second_intervention"]["attempt"] = "attempt-earlier"
                elif attack == "missing-trial":
                    del facts["second_intervention"]
                else:
                    facts["second_intervention"]["injected"] = False
                result = proof.evaluate(contract, request, observations)
                self.assertEqual("FAIL", result["m_verdict"])
                self.assertNotEqual("SUPPORTED", result["method"]["claims"][0]["status"])
                target = result["method"]["diagnoses"][0]["hypotheses"][0]
                self.assertNotEqual("SUPPORTED", target["status"])

    def test_wrapping_predicted_outcome_in_parent_object_is_not_independent_mechanism(self):
        contract, request, observations = method_fixture()
        for hypothesis in contract["diagnoses"][0]["hypotheses"]:
            for predicate in hypothesis["positive_evidence"]:
                predicate["path"] = "/outcome"
                predicate["expected"] = {"result": 1 if predicate["arm"] == "intervention" else 0}
        for name, fact in observations["observer"]["facts"].items():
            if isinstance(fact, dict):
                del fact["mechanism"]
        # There is now no mechanism evidence, only the exact predicted outcome
        # reused through its parent container. Reject this known structural alias.
        with self.assertRaises(ContractError):
            validate_contract(contract)

    def test_evidence_integrity_failure_cannot_leave_method_claim_supported(self):
        contract, request, observations = method_fixture()
        original = proof.build_evidence

        def foreign_collection(*args, **kwargs):
            document = original(*args, **kwargs)
            document["metadata"]["veritrail_observation"]["collection_session_id"] = "foreign-session"
            return document

        with patch.object(proof, "build_evidence", side_effect=foreign_collection):
            result = proof.evaluate(contract, request, observations)
        self.assertEqual("INCONCLUSIVE", result["m_verdict"])
        self.assertFalse(result["method"]["experimental_qualification"])
        self.assertNotEqual("SUPPORTED", result["method"]["claims"][0]["status"])

    def test_request_resolution_cannot_turn_a_declared_intervention_into_no_change(self):
        contract, request, observations = method_fixture()
        # These JSON declarations differ, but both resolve to the same actual
        # stimulus. A syntactic before/after difference is not an intervention.
        change = contract["experiments"][0]["intervention"]
        change["before"] = {"request": "candidate_sha256"}
        change["after"] = request["candidate_sha256"]
        for fact in observations["observer"]["facts"].values():
            if isinstance(fact, dict):
                fact["injected"] = request["candidate_sha256"]
        request["contract_sha256"] = contract_digest(contract)
        with self.assertRaises(ContractError):
            proof.evaluate(contract, request, observations)


if __name__ == "__main__":
    unittest.main()
