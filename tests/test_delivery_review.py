"""Read both ends of a saved delivery. Never use an archived path as permission."""
from __future__ import annotations

from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from veritrail.canonical import sha256_json
from yanji.artifacts import tree_identity
from yanji.attempt_review import review_attempt
from yanji.delivery import DeliveryError
from yanji.delivery_review import _explicit, review_delivery
from yanji.examples import sample
from yanji.proof import evaluate
from yanji.store import read_json, write_json
from yanji.workflow import Product


def codes(report):
    return {item["code"] for item in report["issues"]}


class DeliveryReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        root = cls.root = Path(temp.name)
        example = sample("ledger", root / "example")
        workspace, repair = Path(example["workspace"]), Path(example["repair"])
        product = Product(root / "host")
        product.create("task", read_json(Path(example["contract"])), workspace)
        task = product.store.task_dir("task")

        def change_return(contract, request, observations, output):
            return {**evaluate(contract, request, observations, output), "m_verdict": "PASS"}

        with patch("yanji.workflow.evaluate", side_effect=change_return):
            product.verify("task")
            product.deliver("task", root / "fault")
        product.verify("task")
        try:
            product.deliver("task", root / "blocked")
        except DeliveryError:
            pass
        shutil.copyfile(repair, workspace / repair.name)
        product.verify("task")
        for destination in ("one", "two"):
            product.deliver("task", root / destination)
        with patch("yanji.delivery.write_json", side_effect=OSError("receipt write failed")):
            try:
                product.deliver("task", root / "incomplete")
            except OSError:
                pass
        cls.attempts = {p.name: review_attempt(p, "task") for p in (task / "attempts").iterdir()}
        cls.paths = {Path(read_json(p / "request.json")["destination"]).name: p
                     for p in (task / "deliveries").iterdir()}
        cls.events = {(row["data"]["delivery_id"], row["kind"]): row["data"]
                      for row in product.store._events("task") if "delivery_id" in row["data"]}

    def copy(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        source = self.paths["one"]
        return shutil.copytree(source, Path(temp.name) / source.name)

    def review(self, name="one", *, path=None, destinations=None, **options):
        path = path or self.paths[name]
        kwargs = {"attempts": self.attempts, "requested": self.events.get((path.name, "DELIVERY_REQUESTED")),
                  "finished": self.events.get((path.name, "DELIVERY_FINISHED"))}
        kwargs.update(options)
        if destinations is None:
            destinations = [self.root / name]
        return review_delivery(path, "task", destinations=destinations, **kwargs)

    def test_e04_real_faulty_return_keeps_original_failure_and_matching_artifact(self):
        before = tree_identity(self.paths["fault"])
        report = self.review("fault")
        self.assertEqual(report["source_verdict"], "FAIL")
        self.assertEqual(report["received_verdict"], "PASS")
        self.assertTrue(report["published"])
        self.assertEqual(report["readback"], "MATCH")
        self.assertIn("DELIVERY_VERDICT_MISMATCH", codes(report))
        self.assertNotIn("DELIVERY_ARTIFACT_MISMATCH", codes(report))
        self.assertEqual(before, tree_identity(self.paths["fault"]))

    def test_e05_two_exports_of_one_version(self):
        paths = [self.root / "two", self.root / "one"]
        a, b = [self.review(k, destinations=paths) for k in ("one", "two")]
        self.assertNotEqual(a["delivery_id"], b["delivery_id"])
        self.assertNotEqual(a["destination"], b["destination"])
        self.assertEqual(a["attempt_id"], b["attempt_id"])
        self.assertEqual(a["candidate_sha256"], b["candidate_sha256"])
        for name, report in (("one", a), ("two", b)):
            self.assertEqual(report["destination"], str((self.root / name).resolve()))
            self.assertEqual(report["readback"], "MATCH")
            self.assertEqual(report["issues"], [])

    def test_e06_failed_receipt_write_leaves_staging_files(self):
        report = self.review("incomplete")
        self.assertEqual(report["status"], "ERROR")
        self.assertFalse(report["published"])
        self.assertEqual(report["readback"], "NOT_PUBLISHED")
        self.assertEqual(report["staging_readback"], "NOT_REQUESTED")
        self.assertIn("DELIVERY_ERROR", codes(report))
        path = Path(report["staging"])
        before = tree_identity(path)
        report = self.review("incomplete", destinations=[path])
        self.assertEqual(report["staging_readback"], "MATCH")
        self.assertIn("DELIVERY_STAGING_REMAINS", codes(report))
        self.assertEqual(before, tree_identity(path))

    def test_e13_changed_artifact_with_matching_passes(self):
        file = self.root / "one/artifact/new.txt"
        self.addCleanup(file.unlink)
        file.write_bytes(b"changed")
        report = self.review()
        self.assertEqual((report["source_verdict"], report["received_verdict"]), ("PASS", "PASS"))
        self.assertEqual(report["readback"], "CHANGED")
        self.assertEqual(codes(report), {"DELIVERY_ARTIFACT_MISMATCH"})

    def test_missing_or_changed_destination_receipt(self):
        receipt = self.root / "two/receipt.json"
        self.addCleanup(receipt.write_bytes, receipt.read_bytes())
        receipt.unlink()
        self.assertEqual(self.review("two")["readback"], "MISSING")
        shutil.copyfile(self.root / "one/receipt.json", receipt)
        self.assertIn("DELIVERY_TARGET_RECEIPT_MISMATCH", codes(self.review("two")))

    def test_explicit_path_is_required_even_if_archive_points_to_valid_directory(self):
        with patch("yanji.delivery_review._artifact", side_effect=AssertionError("unexpected read")):
            report = self.review(destinations=[self.root / "two"])
        self.assertEqual(report["readback"], "NOT_REQUESTED")
        self.assertEqual(codes(report), {"DELIVERY_NOT_REQUESTED"})

    def test_only_the_selected_path_can_be_resolved(self):
        selected = self.root / "EXAMPL~1"
        recorded = str(self.root / "one")
        with patch("yanji.delivery_review.checked_path", return_value=Path(recorded)) as resolve:
            self.assertEqual(_explicit(recorded, [selected]), selected)
            resolve.assert_called_once_with(selected, exists=False)
        with patch("yanji.delivery_review.checked_path", side_effect=ValueError("unsafe path")):
            self.assertIsNone(_explicit(recorded, [selected]))

    def test_link_to_a_valid_export_does_not_select_it(self):
        link = self.root / "linked"
        try:
            link.symlink_to(self.root / "one", target_is_directory=True)
        except OSError as exc:
            self.skipTest(f"Cannot create a directory link here: {exc}")
        self.addCleanup(link.unlink)
        with patch("yanji.delivery_review._artifact", side_effect=AssertionError("followed link")):
            report = self.review(destinations=[link])
        self.assertEqual(report["readback"], "NOT_REQUESTED")
        self.assertIsNone(report["actual_sha256"])

    def test_blocked_without_export_is_not_a_mismatch(self):
        report = self.review("blocked")
        self.assertEqual(report["readback"], "NOT_PUBLISHED")
        self.assertEqual(report["source_verdict"], "FAIL")
        self.assertEqual(report["issues"], [])

    def test_missing_folder_or_events(self):
        path = self.paths["one"]
        report = self.review(path=self.root / path.name)
        self.assertIn("DELIVERY_MISSING_FILE", codes(report))
        self.assertIsNone(report["published"])
        self.assertFalse((self.root / path.name).exists())
        report = self.review(requested=None, finished=None)
        self.assertEqual([i["code"] for i in report["issues"]], ["DELIVERY_MISSING_EVENT"] * 2)
        self.assertIn("DELIVERY_ATTEMPT_MISMATCH", codes(self.review(attempts={})))

    def test_source_and_received_are_each_required_and_checked_against_history(self):
        for name in ("source/acceptance-report.json", "received.json"):
            with self.subTest(name=name):
                path = self.copy()
                (path / name).unlink()
                report = self.review(path=path)
                self.assertIn("DELIVERY_MISSING_FILE", codes(report))
                self.assertIn("DELIVERY_HASH_MISMATCH", codes(report))
                self.assertIsNone(report["received_verdict" if name == "received.json" else "source_verdict"])

    def test_missing_final_record_does_not_imply_nothing_was_exported(self):
        path = self.copy()
        (path / "outcome.json").unlink()
        report = self.review(path=path, finished=None)
        self.assertIsNone(report["published"])
        self.assertIsNotNone(report["actual_sha256"])
        self.assertIn("DELIVERY_MISSING_FILE", codes(report))

    def test_published_files_survive_a_false_negative_outcome(self):
        path = self.copy()
        outcome = {**read_json(path / "outcome.json"), "published": False, "status": "ERROR"}
        write_json(path / "outcome.json", outcome, replace=True)
        finished = {**self.events[(path.name, "DELIVERY_FINISHED")], "outcome_sha256": sha256_json(outcome)}
        report = self.review(path=path, finished=finished)
        self.assertFalse(report["published"])
        self.assertEqual(report["readback"], "MATCH")
        self.assertIn("DELIVERY_PUBLICATION_MISMATCH", codes(report))

    def test_a_missing_or_unreadable_artifact_never_matches_the_receipt(self):
        path = self.root / "two/artifact"
        parked = path.with_name("aside")
        path.rename(parked)
        try:
            self.assertEqual(self.review("two")["readback"], "MISSING")
            path.write_bytes(b"not a directory")
            self.assertEqual(self.review("two")["readback"], "UNREADABLE")
        finally:
            path.unlink(missing_ok=True)
            parked.rename(path)

    def test_rehashed_request_cannot_change_delivery_identity(self):
        path = self.copy()
        request = {**read_json(path / "request.json"), "task_id": "other"}
        write_json(path / "request.json", request, replace=True)
        requested = {"delivery_id": path.name, "request_sha256": sha256_json(request)}
        report = self.review(path=path, requested=requested)
        self.assertIn("DELIVERY_IDENTITY_MISMATCH", codes(report))
