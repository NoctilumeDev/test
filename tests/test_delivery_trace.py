"""Delivery observations are independent of the returned verdict and of each other."""
from __future__ import annotations

import hashlib
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from veritrail.canonical import sha256_json
from yanji.artifacts import tree_identity
from yanji.delivery import DeliveryError
from yanji.examples import sample
from yanji.proof import evaluate
from yanji.store import read_json
from yanji.workflow import Product


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class DeliveryTraceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        example = sample("ledger", self.root / "example")
        self.workspace = Path(example["workspace"])
        self.repair = Path(example["repair"])
        self.product = Product(self.root / "host")
        self.product.create("task", read_json(Path(example["contract"])), self.workspace)
        self.task = self.product.store.task_dir("task")

    def traces(self):
        return {Path(read_json(path)["destination"]).name: path.parent
                for path in (self.task / "deliveries").glob("*/request.json")}

    def check_events(self, directory):
        events = {item["kind"]: item["data"] for item in self.product.store._events("task")
                  if item["data"].get("delivery_id") == directory.name}
        self.assertEqual(events["DELIVERY_REQUESTED"]["request_sha256"],
                         sha256_json(read_json(directory / "request.json")))
        end = events["DELIVERY_FINISHED"]
        self.assertEqual(end["outcome_sha256"], sha256_json(read_json(directory / "outcome.json")))
        for name, relative in (("source", "source/acceptance-report.json"), ("received", "received.json")):
            file = directory / relative
            self.assertEqual(end[name + "_sha256"], digest(file) if file.exists() else None)

    def test_persistent_return_fault_cannot_rewrite_the_source_verdict(self):
        # The original gate still receives the faulty value. Recording must
        # reveal what happened even when the wrong program actually got out.
        def change_return(contract, request, observations, output):
            result = evaluate(contract, request, observations, output)
            self.assertEqual(result["m_verdict"], "FAIL")
            return {**result, "m_verdict": "PASS"}

        destination = self.root / "released"
        with patch("yanji.workflow.evaluate", side_effect=change_return):
            checked = self.product.verify("task")
            self.assertTrue(checked["delivery_eligible"])
            self.product.deliver("task", destination)
        directory = self.traces()["released"]
        source = read_json(directory / "source/acceptance-report.json")
        received = read_json(directory / "received.json")
        outcome = read_json(directory / "outcome.json")
        self.assertEqual(source["acceptance_id"], directory.name)
        self.assertEqual(source["verdict"], "FAIL")
        self.assertEqual(received["m_verdict"], "PASS")
        self.assertTrue(received["delivery_eligible"])
        self.assertEqual(outcome["status"], "DELIVERED")
        self.assertTrue(outcome["published"])
        self.assertTrue(outcome["verification_started"])
        self.assertEqual(tree_identity(destination / "artifact")["sha256"], source["subject"]["version"])
        self.assertEqual(source["subject"]["version"], received["candidate_sha256"])
        self.assertEqual(outcome["receipt_sha256"], digest(destination / "receipt.json"))
        self.assertEqual(digest(directory / "receipt.json"), digest(destination / "receipt.json"))
        self.check_events(directory)

    def test_same_attempt_two_deliveries_keep_distinct_source_and_received_records(self):
        shutil.copyfile(self.repair, self.workspace / self.repair.name)
        result = self.product.verify("task")
        self.assertTrue(result["delivery_eligible"])
        self.product.deliver("task", self.root / "one")
        first = tree_identity(self.traces()["one"])
        self.product.deliver("task", self.root / "two")
        traces = self.traces()
        self.assertEqual(set(traces), {"one", "two"})
        self.assertNotEqual(traces["one"].name, traces["two"].name)
        self.assertEqual(first, tree_identity(traces["one"]))
        for destination, directory in traces.items():
            self.assertRegex(directory.name, r"^delivery-[0-9a-f]{32}$")
            self.assertEqual(read_json(directory / "source/acceptance-report.json")["acceptance_id"], directory.name)
            received = read_json(directory / "received.json")
            self.assertEqual(received["request"], result["request"])
            self.assertEqual(received["m_verdict"], "PASS")
            for file in ("request.json", "received.json", "outcome.json"):
                record = read_json(directory / file)
                self.assertEqual(record["delivery_id"], directory.name)
                self.assertEqual(record["attempt_id"], result["request"]["attempt_id"])
                self.assertEqual(Path(record["destination"]), (self.root / destination).resolve())
            self.check_events(directory)

    def test_rejection_before_and_after_recheck_differ(self):
        with self.assertRaises(DeliveryError):
            self.product.deliver("task", self.root / "no-check")
        before = self.traces()["no-check"]
        initial = read_json(before / "outcome.json")
        self.assertFalse(initial["verification_started"])
        self.assertEqual(initial["status"], "BLOCKED")
        self.assertIsNone(initial["attempt_id"])
        self.assertFalse((before / "received.json").exists())
        self.check_events(before)
        self.assertEqual(self.product.verify("task")["m_verdict"], "FAIL")
        with self.assertRaises(DeliveryError):
            self.product.deliver("task", self.root / "rejected")
        after = self.traces()["rejected"]
        final = read_json(after / "outcome.json")
        self.assertTrue(final["verification_started"])
        self.assertEqual(final["status"], "BLOCKED")
        self.assertFalse(final["published"])
        self.assertEqual(read_json(after / "source/acceptance-report.json")["verdict"], "FAIL")
        self.assertEqual(read_json(after / "received.json")["m_verdict"], "FAIL")
        self.assertFalse((self.root / "rejected").exists())
        self.check_events(after)

    def test_reused_delivery_id_does_not_overwrite_an_earlier_request(self):
        with self.assertRaises(DeliveryError):
            self.product.deliver("task", self.root / "one")
        first = self.traces()["one"]
        original = tree_identity(first)
        with patch("yanji.trace.uuid") as ids:
            ids.uuid4.return_value.hex = first.name.removeprefix("delivery-")
            with self.assertRaises(FileExistsError):
                self.product.deliver("task", self.root / "two")
        self.assertEqual(tree_identity(first), original)
        self.assertFalse((self.root / "two").exists())

    def test_changed_workspace_blocks_before_m_and_leaves_no_fictitious_source(self):
        shutil.copyfile(self.repair, self.workspace / self.repair.name)
        self.assertTrue(self.product.verify("task")["delivery_eligible"])
        (self.workspace / "new.txt").write_bytes(b"changed")
        with self.assertRaises(DeliveryError):
            self.product.deliver("task", self.root / "stale")
        directory = self.traces()["stale"]
        self.assertFalse((directory / "source").exists())
        received = read_json(directory / "received.json")
        self.assertEqual(received["m_verdict"], "UNAVAILABLE")
        self.assertIn("CANDIDATE_CHANGED", received["reasons"])
        self.assertFalse(read_json(directory / "outcome.json")["verification_started"])
        self.check_events(directory)

    def test_interruption_and_post_publication_failure_are_not_silent(self):
        shutil.copyfile(self.repair, self.workspace / self.repair.name)
        self.product.verify("task")
        with patch("yanji.workflow.evaluate", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.product.deliver("task", self.root / "interrupted")
        stopped = self.traces()["interrupted"]
        interrupted = read_json(stopped / "outcome.json")
        self.assertEqual(interrupted["status"], "INTERRUPTED")
        self.assertTrue(interrupted["verification_started"])
        self.assertFalse(interrupted["published"])
        self.assertFalse((stopped / "received.json").exists())
        self.check_events(stopped)
        with patch.object(self.product.store, "save", side_effect=OSError("lost state write")):
            with self.assertRaisesRegex(OSError, "lost state write"):
                self.product.deliver("task", self.root / "partial")
        partial = self.traces()["partial"]
        outcome = read_json(partial / "outcome.json")
        self.assertEqual(outcome["status"], "ERROR")
        self.assertTrue(outcome["published"])
        self.assertEqual(digest(self.root / "partial/receipt.json"), outcome["receipt_sha256"])
        self.check_events(partial)
