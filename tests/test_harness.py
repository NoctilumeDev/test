"""Host boundary attacks; domain facts come from real subprocess/SQLite runs."""
import copy
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from testlab.harness import check, evidence_document, projected_facts, read_json, run, write_json
from veritrail.acceptance_evaluation import evaluate_acceptance
from veritrail.acceptance_plan import seal_acceptance_plan
from veritrail.evidence import import_evidence_document


ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "contracts" / "ledger-v1.json"
FIXED = ROOT / "experiments" / "ledger" / "candidate_fixed.py"
BUGGY = ROOT / "experiments" / "ledger" / "candidate.py"


class HostGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.base = Path(cls.temp.name)
        cls.success = cls.base / "success"
        cls.initial = run(FIXED, CONTRACT, cls.success)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def copy_success(self, directory):
        target = Path(directory) / "retained"
        shutil.copytree(self.success, target)
        return target

    def assert_blocked(self, output, reason, candidate=FIXED, contract=CONTRACT):
        result = check(candidate, contract, output)
        self.assertFalse(result["delivery_eligible"], result)
        self.assertIn(reason, result["reasons"], result)

    def test_real_correct_candidate_is_eligible_with_retained_bundle(self):
        self.assertEqual(self.initial, {"delivery_eligible": True, "m_verdict": "PASS", "execution_status": "COMPLETED", "reasons": []})
        report = read_json(self.success / "acceptance" / "acceptance-report.json")
        self.assertEqual(report["verdict"], "PASS")
        self.assertEqual(read_json(self.success / "request.json")["candidate_sha256"], read_json(self.success / "observation" / "request.json")["candidate_sha256"])

    def test_sources_of_the_selected_verifier_are_retained(self):
        import hashlib
        identity = read_json(self.success / "tool-identity.json")
        for name, digest in identity["sources"].items():
            source = self.success / "tool-sources" / name
            self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), digest)

    def test_generic_domain_unknown_fact_cannot_become_true_or_false(self):
        raw = {"facts": {"observed_failure": False, "unobserved_success": True, "unobserved_failure": False, "measurements": {"attempts": 2}},
               "fact_validity": {"observed_failure": True, "unobserved_success": False, "unobserved_failure": False}}
        projected = projected_facts(raw)
        self.assertEqual(projected, {"observed_failure": False, "measurements": {"attempts": 2}})

    def test_new_domain_cannot_fall_back_to_ledger_when_validity_is_missing(self):
        for domain in ("compiler", "distributed", "operating_system"):
            with self.subTest(domain=domain), self.assertRaisesRegex(ValueError, "fact_validity"):
                projected_facts({"facts": {"claimed_success": True}}, domain)

    def test_unknown_domain_is_rejected_before_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            contract = Path(directory) / "contract.json"
            data = read_json(CONTRACT)
            data["domain"] = "not-an-approved-observer"
            write_json(contract, data)
            output = Path(directory) / "never-run"
            with self.assertRaisesRegex(ValueError, "Unsupported domain"):
                run(FIXED, contract, output)
            self.assertFalse(output.exists())

    def test_real_domain_failure_blocks_delivery(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "failure"
            result = run(BUGGY, CONTRACT, output)
            self.assertEqual(result["m_verdict"], "FAIL")
            self.assertEqual(result["execution_status"], "COMPLETED")
            self.assertFalse(result["delivery_eligible"])

    def test_missing_database_blocks_an_existing_pass(self):
        with tempfile.TemporaryDirectory() as directory:
            output = self.copy_success(directory)
            (output / "observation" / "normal" / "ledger.sqlite3").unlink()
            self.assert_blocked(output, "RETAINED_EVIDENCE_CHANGED_OR_MISSING")

    def test_modified_raw_database_blocks_an_existing_pass(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as directory:
            output = self.copy_success(directory)
            db = sqlite3.connect(output / "observation" / "normal" / "ledger.sqlite3")
            try:
                db.execute("UPDATE accounts SET balance = 9999 WHERE account_id = 'payer'")
                db.commit()
            finally:
                db.close()
            self.assert_blocked(output, "RETAINED_EVIDENCE_CHANGED_OR_MISSING")

    def test_new_candidate_cannot_reuse_old_pass(self):
        self.assert_blocked(self.success, "CANDIDATE_CHANGED", candidate=BUGGY)

    def test_post_pass_candidate_edit_needs_fresh_run(self):
        with tempfile.TemporaryDirectory() as directory:
            candidate = Path(directory) / "candidate.py"
            candidate.write_bytes(FIXED.read_bytes() + b"\n# edit after acceptance\n")
            self.assert_blocked(self.success, "CANDIDATE_CHANGED", candidate=candidate)

    def test_contract_change_does_not_inherit_old_qualification(self):
        with tempfile.TemporaryDirectory() as directory:
            contract = Path(directory) / "contract.json"
            changed = read_json(CONTRACT)
            changed["required_facts"] = ["normal_payment_consistent"]
            write_json(contract, changed)
            self.assert_blocked(self.success, "CONTRACT_CHANGED", contract=contract)

    def test_modified_sealed_plan_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            output = self.copy_success(directory)
            plan = read_json(output / "plan.json")
            plan["assertions"] = plan["assertions"][:1]
            write_json(output / "plan.json", plan)
            self.assert_blocked(output, "RETAINED_EVIDENCE_CHANGED_OR_MISSING")

    def test_m_rejects_evidence_bound_to_another_sealed_plan(self):
        plan = read_json(self.success / "plan.json")
        changed = copy.deepcopy(plan)
        changed.pop("seal")
        changed["version"] += 1
        changed = seal_acceptance_plan(changed)
        evidence = import_evidence_document(read_json(self.success / "evidence.json"), "evidence.json")
        result = evaluate_acceptance(changed, [evidence], "COMPLETED")
        self.assertEqual(result["verdict"], "INCONCLUSIVE")

    def test_m_missing_evidence_is_pending_not_success(self):
        result = evaluate_acceptance(read_json(self.success / "plan.json"), [], "COMPLETED")
        self.assertEqual(result["verdict"], "PENDING")

    def test_m_budget_stop_with_all_good_facts_is_not_pass(self):
        evidence = import_evidence_document(read_json(self.success / "evidence.json"), "evidence.json")
        result = evaluate_acceptance(read_json(self.success / "plan.json"), [evidence], "ABORTED")
        self.assertEqual(result["verdict"], "PENDING")

    def test_interruption_is_retained_and_never_delivery(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch("testlab.harness.ledger.observe", side_effect=KeyboardInterrupt):
                output = Path(directory) / "aborted"
                result = run(FIXED, CONTRACT, output)
            self.assertFalse(result["delivery_eligible"])
            self.assertEqual(result["execution_status"], "ABORTED")
            self.assertEqual(result["m_verdict"], "PENDING")
            self.assertTrue((output / "execution-error.json").is_file())

    def test_real_timeout_cannot_qualify(self):
        with tempfile.TemporaryDirectory() as directory:
            candidate = Path(directory) / "hang.py"
            candidate.write_text("import time\ntime.sleep(30)\n", encoding="utf-8")
            with patch("testlab.ledger.PROCESS_TIMEOUT_SECONDS", 0.1):
                result = run(candidate, CONTRACT, Path(directory) / "timeout")
            self.assertFalse(result["delivery_eligible"])
            self.assertEqual(result["execution_status"], "ERROR")
            self.assertEqual(result["m_verdict"], "PENDING")

    def test_observed_counterexample_survives_other_incomplete_scenarios(self):
        plan = read_json(self.success / "plan.json")
        request = read_json(self.success / "request.json")
        observation = read_json(self.success / "observation.json")
        observation["execution_complete"] = False
        observation["facts"]["concurrent_idempotent"] = False
        observation["scenario_validity"] = {"normal": False, "concurrent": True, "lost_ack": False, "rollback": False}
        doc = evidence_document(plan, request, observation)
        self.assertNotIn("normal_payment_consistent", doc["facts"])
        self.assertIs(doc["facts"]["concurrent_idempotent"], False)
        result = evaluate_acceptance(plan, [import_evidence_document(doc, "partial.json")], "ERROR")
        self.assertEqual(result["verdict"], "FAIL")

    def test_run_directory_cannot_overwrite_preserved_attempt(self):
        with self.assertRaises(FileExistsError):
            run(FIXED, CONTRACT, self.success)


if __name__ == "__main__":
    unittest.main()

