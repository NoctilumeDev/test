"""Review saved attempts off-line, including intact failures and missing evidence."""
from __future__ import annotations

from pathlib import Path
import shutil
import tempfile
import unittest

from yanji.artifacts import tree_identity
from yanji.attempt_review import review_attempt
from yanji.examples import sample
from yanji.method_examples import sample as diagnosis
from yanji.store import read_json, write_json
from yanji.workflow import Product


def verify(root, example):
    product = Product(root / "host")
    product.create("task", read_json(Path(example["contract"])), Path(example["workspace"]))
    attempt_id = product.verify("task")["request"]["attempt_id"]
    return product.store.task_dir("task") / "attempts" / attempt_id


def codes(review):
    return {issue["code"] for issue in review["issues"]}


class AttemptReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        root = Path(temp.name)
        cls.saved = verify(root, sample("ledger", root / "example"))

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = shutil.copytree(self.saved, Path(temp.name) / self.saved.name)
        self.source = self.path / "acceptance/acceptance-report.json"

    def review(self):
        before = tree_identity(self.path)
        report = review_attempt(self.path, "task")
        self.assertEqual(before, tree_identity(self.path))
        for issue in report["issues"]:
            self.assertEqual(set(issue), {"code", "file", "zh", "en"})
            self.assertFalse(Path(issue["file"]).is_absolute())
        return report

    def refresh_inventory(self, **changes):
        # Reproduce a consistent inventory over a semantically inconsistent record.
        path = self.path / "receipt.json"
        files = tree_identity(self.path)["files"]
        del files["receipt.json"]
        write_json(path, {**read_json(path), **changes, "files": files}, replace=True)

    def test_moved_failure_is_not_a_discrepancy(self):
        review = self.review()
        self.assertEqual(review["issues"], [])
        self.assertEqual((review["source_verdict"], review["received_verdict"]), ("FAIL", "FAIL"))
        self.assertEqual(review["counts"], dict(expected=6, passed=4, failed=2, unknown=0))
        self.assertEqual(review["request"], read_json(self.path / "request.json"))
        self.assertEqual(review["plan_sha256"], read_json(self.source)["plan"]["sha256"])

    def test_intact_pending_includes_compiled_obligations(self):
        root = self.path.parent
        attempt = verify(root, diagnosis(root / "example", "missing-mechanism"))
        review = review_attempt(attempt, "task")
        self.assertEqual(review["issues"], [])
        self.assertEqual(review["source_verdict"], "PENDING")
        self.assertEqual(review["counts"], dict(expected=87, passed=65, failed=2, unknown=20))

    def test_host_and_receipt_cannot_override_source_failure(self):
        path = self.path / "result.json"
        write_json(path, {**read_json(path), "m_verdict": "PASS"}, replace=True)
        self.refresh_inventory(m_verdict="PASS")
        review = self.review()
        self.assertEqual(codes(review), {"ATTEMPT_VERDICT_MISMATCH"})
        self.assertEqual((review["source_verdict"], review["received_verdict"]), ("FAIL", "PASS"))

    def test_host_cannot_shrink_the_denominator(self):
        path = self.path / "result.json"
        result = read_json(path)
        result["ledger"] = [row for row in result["ledger"] if row["status"] == "PASS"]
        result["coverage"].update(expected=4, evaluated=4, denominator=[r["id"] for r in result["ledger"]])
        write_json(path, result, replace=True)
        self.refresh_inventory()
        review = self.review()
        self.assertEqual(codes(review), {"ATTEMPT_RULE_MISMATCH", "ATTEMPT_COVERAGE_MISMATCH"})
        self.assertEqual(review["counts"], dict(expected=6, passed=4, failed=2, unknown=0))

    def test_duplicate_rule_no_longer_counts_as_a_known_result(self):
        source = read_json(self.source)
        rows = source["rule_results"]
        rows.append(next(r for r in rows if r["status"] == "FAIL" and r["id"].startswith("obligation-")))
        write_json(self.source, source, replace=True)
        review = self.review()
        self.assertIn("ATTEMPT_RULE_MISMATCH", codes(review))
        self.assertEqual(review["counts"], dict(expected=6, passed=4, failed=1, unknown=1))

    def test_missing_source_cannot_be_filled_from_the_host(self):
        self.source.unlink()
        review = self.review()
        self.assertIn("ATTEMPT_MISSING_FILE", codes(review))
        self.assertIn("ATTEMPT_FILES_MISMATCH", codes(review))
        self.assertIsNone(review["source_verdict"])
        self.assertEqual(review["received_verdict"], "FAIL")
        self.assertEqual(review["counts"], dict(expected=6, passed=0, failed=0, unknown=6))

    def test_ambiguous_json_cannot_overwrite_the_verdict(self):
        self.source.write_bytes(b'{"verdict":"FAIL","verdict":"PASS"}')
        review = self.review()
        self.assertIn("ATTEMPT_UNREADABLE_FILE", codes(review))
        self.assertIsNone(review["source_verdict"])

    def test_changed_observation_disagrees_with_retained_evidence(self):
        path = self.path / "observations.json"
        observations = read_json(path)
        observations["domain"]["facts"]["concurrent_idempotent"] = True
        write_json(path, observations, replace=True)
        self.refresh_inventory()
        self.assertIn("ATTEMPT_EVIDENCE_MISMATCH", codes(self.review()))

    def test_wrong_task_and_missing_contract(self):
        self.assertIn("ATTEMPT_REQUEST_MISMATCH", codes(review_attempt(self.path, "other")))
        (self.path / "contract.json").unlink()
        report = self.review()
        self.assertIn("ATTEMPT_CONTRACT_MISMATCH", codes(report))
        self.assertIsNone(report["counts"]["expected"])
        self.assertEqual(report["source_verdict"], "FAIL")
