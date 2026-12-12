"""Verify delivery messages against the files each side originally wrote."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from veritrail.canonical import sha256_bytes, sha256_json
from yanji import exchange
from yanji.artifacts import tree_identity
from yanji.attempt_review import review_attempt
from yanji.delivery import DeliveryError
from yanji.delivery_review import review_delivery
from yanji.examples import sample
from yanji.proof import evaluate
from yanji.store import read_json, write_json
from yanji.workflow import Product


def codes(report):
    return {issue["code"] for issue in report["issues"]}


class DeliveryExchangeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = root = Path(temp.name)
        example = sample("ledger", root / "example")
        workspace, repair = Path(example["workspace"]), Path(example["repair"])
        cls.contract = read_json(Path(example["contract"]))
        product = Product(root / "host")
        product.create("task", cls.contract, workspace)
        task = product.store.task_dir("task")

        def corrupt_return(*args):
            return {**evaluate(*args), "m_verdict": "PASS"}

        with patch("yanji.workflow.evaluate", side_effect=corrupt_return):
            product.verify("task")
            product.deliver("task", root / "fault")
        product.verify("task")
        try:
            product.deliver("task", root / "blocked")
        except DeliveryError:
            pass
        shutil.copyfile(repair, workspace / repair.name)
        product.verify("task")
        product.deliver("task", root / "good")
        with patch("yanji.trace.exchange.save", side_effect=OSError("unavailable")):
            product.deliver("task", root / "missing")
        cls.attempts = {p.name: review_attempt(p, "task") for p in (task / "attempts").iterdir()}
        cls.paths = {Path(read_json(p / "request.json")["destination"]).name: p
                     for p in (task / "deliveries").iterdir()}
        cls.events = {(row["data"]["delivery_id"], row["kind"]): row["data"]
                      for row in product.store._events("task") if "delivery_id" in row["data"]}

    def copy(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        source = self.paths["good"]
        return shutil.copytree(source, Path(temp.name) / source.name)

    def review(self, name="good", *, path=None, requested=None, finished=None):
        path = path or self.paths[name]
        return review_delivery(path, "task", self.attempts,
                               requested or self.events[path.name, "DELIVERY_REQUESTED"],
                               finished or self.events[path.name, "DELIVERY_FINISHED"], [self.root / name])

    def test_source_received_and_export_have_their_own_evidence(self):
        path = self.paths["fault"]
        before = tree_identity(path)
        end = self.events[path.name, "DELIVERY_FINISHED"]
        version = read_json(path / "receipt.json")["candidate"]["sha256"]
        for event, original, key, value in (("verdict", "source/acceptance-report.json", "verdict", "FAIL"),
                                            ("received", "received.json", "m_verdict", "PASS"),
                                            ("export", "outcome.json", "published", True)):
            file = path / "messages" / f"{event}.json"
            message = exchange.load(file, event=event)
            self.assertEqual(message["task_id"], "task")
            self.assertEqual(message["object_id"], self.contract["id"])
            self.assertEqual(message["contract_sha256"], sha256_json(self.contract))
            self.assertEqual(message["version"], version)
            self.assertEqual(message["run_id"], path.name)
            self.assertEqual(message["recorded_at"], end["messages_recorded_at"])
            self.assertEqual(sha256_bytes(file.read_bytes()), end["message_sha256"][event])
            self.assertEqual(message["data"][key], value)
            self.assertEqual(message["evidence"], [{"path": original,
                                                    "sha256": sha256_bytes((path / original).read_bytes())}])
        report = self.review("fault")
        self.assertIn("DELIVERY_VERDICT_MISMATCH", codes(report))
        self.assertNotIn("DELIVERY_MESSAGE_MISMATCH", codes(report))
        self.assertEqual(report["readback"], "MATCH")
        self.assertEqual(before, tree_identity(path))

    def test_rejected_version_is_identified_without_claiming_export(self):
        path = self.paths["blocked"]
        message = exchange.load(path / "messages/export.json")
        self.assertEqual(message["version"], read_json(path / "received.json")["candidate_sha256"])
        self.assertIsNotNone(message["version"])
        self.assertEqual(message["data"]["status"], "BLOCKED")
        self.assertFalse(message["data"]["published"])
        self.assertEqual(self.review("blocked")["issues"], [])

    def test_rehashed_message_and_history_still_disagree_with_original(self):
        for event, key, value in (("verdict", "verdict", "FAIL"), ("received", "m_verdict", "FAIL"),
                                  ("export", "published", False)):
            with self.subTest(event=event):
                path = self.copy()
                file = path / "messages" / f"{event}.json"
                message = exchange.load(file)
                message["data"][key] = value
                message["sha256"] = sha256_json({k: v for k, v in message.items() if k != "sha256"})
                write_json(file, exchange.validate(message), replace=True)
                end = deepcopy(self.events[path.name, "DELIVERY_FINISHED"])
                end["message_sha256"][event] = sha256_bytes(file.read_bytes())
                report = self.review(path=path, finished=end)
                self.assertIn("DELIVERY_MESSAGE_MISMATCH", codes(report))
                self.assertEqual((report["source_verdict"], report["received_verdict"]), ("PASS", "PASS"))
                self.assertEqual(report["readback"], "MATCH")

    def test_message_deletion_and_extra_message_are_visible(self):
        path = self.copy()
        directory = path / "messages"
        (directory / "received.json").rename(directory / "unexpected.json")
        report = self.review(path=path)
        self.assertIn("DELIVERY_MESSAGE_SET", codes(report))
        self.assertIn("messages/received.json", {item["file"] for item in report["issues"]})
        directory.rename(path / "aside")
        self.assertIn("DELIVERY_MESSAGE_SET", codes(self.review(path=path)))

    def test_raw_bytes_are_checked_even_when_the_json_values_are_unchanged(self):
        path = self.copy()
        original = path / "outcome.json"
        original.write_bytes(original.read_bytes() + b"\n")
        report = self.review(path=path)
        self.assertIn("DELIVERY_MESSAGE_MISMATCH", codes(report))
        self.assertNotIn("DELIVERY_EVENT_MISMATCH", codes(report))
        self.assertEqual(report["readback"], "MATCH")

    def test_replaced_export_does_not_rewrite_the_original_pass(self):
        extra = self.root / "good/artifact/new.txt"
        extra.write_bytes(b"changed")
        self.addCleanup(extra.unlink)
        report = self.review()
        self.assertIn("DELIVERY_ARTIFACT_MISMATCH", codes(report))
        self.assertNotIn("DELIVERY_MESSAGE_MISMATCH", codes(report))
        self.assertEqual((report["source_verdict"], report["received_verdict"]), ("PASS", "PASS"))
        self.assertEqual(report["readback"], "CHANGED")

    def test_failed_message_writes_do_not_hide_or_control_delivery(self):
        report = self.review("missing")
        self.assertTrue(report["published"])
        self.assertEqual(report["readback"], "MATCH")
        self.assertIn("DELIVERY_MESSAGE_SET", codes(report))
        self.assertEqual((report["source_verdict"], report["received_verdict"]), ("PASS", "PASS"))

    def test_old_trace_needs_no_messages(self):
        path = self.copy()
        request = read_json(path / "request.json")
        del request["object_id"], request["message_protocol"]
        write_json(path / "request.json", request, replace=True)
        start = {**self.events[path.name, "DELIVERY_REQUESTED"], "request_sha256": sha256_json(request)}
        end = dict(self.events[path.name, "DELIVERY_FINISHED"])
        del end["message_sha256"], end["messages_recorded_at"]
        (path / "messages").rename(path / "aside")
        self.assertEqual(self.review(path=path, requested=start, finished=end)["issues"], [])
