"""Exercise the local reviewer on the product's files, without a writable store."""
from __future__ import annotations

from pathlib import Path
import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

from yanji import revision
from yanji.examples import demo, sample
from yanji.reconcile import load_record, reconcile, render_reconciliation
from yanji.store import read_json, write_json
from yanji.workflow import Product


def codes(report):
    return {issue["code"] for issue in report["findings"]}


def inventory(path):
    return {p.relative_to(path): (p.stat().st_mtime_ns, p.stat().st_size) for p in path.rglob("*")}


class ReadOnlyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_strict_json_without_object_requirement(self):
        file = self.root / "record"
        for text, value in (("null", None), ('"text"', "text"), ("3", 3), ('[{"ok":true}]', [{"ok": True}])):
            file.write_text(text, encoding="utf-8")
            self.assertEqual(load_record(file), value)
        for text in ('[{"key":1,"key":2}]', "NaN", "-Infinity", "1e999"):
            file.write_text(text, encoding="utf-8")
            with self.assertRaises(ValueError):
                load_record(file)
        file.write_text("true", encoding="utf-8")
        link = self.root / "linked"
        os.link(file, link)
        with self.assertRaises(ValueError):
            load_record(link)

    def test_missing_task_never_creates_a_store(self):
        for task in ("missing", ".."):
            with self.assertRaises(ValueError):
                reconcile(self.root / "absent", task)
        self.assertFalse(list(self.root.iterdir()))

    def test_real_revision_and_changed_frozen_contract(self):
        example = sample("ledger", self.root / "example")
        product = Product(self.root / "host")
        key = self.root / "operator.key"
        revision.create_operator_key(key)
        contract = read_json(Path(example["contract"]))
        product.create("task", contract, Path(example["workspace"]), revision_key=key)
        proposal = product.propose_revision("task", {**contract, "version": contract["version"] + 1})
        decisions = [{"change_id": c["change_id"], "action": c["required_action"], "reason": "Reviewed"}
                     for c in proposal["changes"]]
        product.revise("task", proposal["proposal_id"], revision.authorize(proposal, key, decisions), key)
        key.unlink()  # The reviewer must never require a signing key.
        self.assertEqual(reconcile(self.root / "host", "task")["findings"], [])
        file = self.root / "host/task/contracts/0001.json"
        write_json(file, {**contract, "version": 99}, replace=True)
        self.assertIn("CONTRACT_MISMATCH", codes(reconcile(self.root / "host", "task")))


class ReconcileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.example = Path(temp.name) / "example"
        demo(cls.example)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.host = Path(temp.name) / "host"
        self.task = shutil.copytree(self.example / "host/demo", self.host / "demo")
        self.events = sorted((self.task / "events").iterdir())
        self.delivery = self.example / "delivery"

    def review(self):
        return reconcile(self.host, "demo", [self.delivery])

    def test_normal_history_is_read_only_and_has_no_delivery_authority(self):
        before = inventory(self.example), inventory(self.host)
        with patch("yanji.store.TaskStore.__init__", side_effect=AssertionError("opened writable store")):
            report = self.review()
        self.assertEqual(before, (inventory(self.example), inventory(self.host)))
        self.assertEqual(report["schema_version"], "yanji-reconciliation/1")
        self.assertEqual(report["findings"], [])
        self.assertNotIn("delivery_eligible", report)
        self.assertEqual([row["source_verdict"] for row in report["attempts"]], ["FAIL", "PASS"])
        self.assertEqual(report["agent_runs"][0]["action"], "candidate")
        self.assertEqual(report["deliveries"][0]["readback"], "MATCH")
        self.assertEqual(report["progress"]["last_event_sequence"], len(self.events))
        for lang in ("zh", "en"):
            text = render_reconciliation(report, lang, True)
            self.assertIn(report["generated_at"], text)
            self.assertIn("FAIL", text)
            self.assertIn("PASS", text)

    def test_event_gap_keeps_later_records_visible(self):
        self.events[1].unlink()
        report = self.review()
        self.assertIn("EVENT_CHAIN_MISMATCH", codes(report))
        self.assertEqual(report["progress"]["last_event_sequence"], 1)
        self.assertEqual(report["deliveries"][0]["readback"], "MATCH")

    @unittest.skipUnless(os.name == "nt", "Windows native 8.3 aliases")
    def test_short_name_selects_the_recorded_long_directory(self):
        import ctypes
        from ctypes import wintypes

        short_path = ctypes.WinDLL("kernel32", use_last_error=True).GetShortPathNameW
        short_path.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
        short_path.restype = wintypes.DWORD
        buffer = ctypes.create_unicode_buffer(32768)
        original = self.delivery.resolve()
        size = short_path(str(original), buffer, len(buffer))
        self.assertTrue(0 < size < len(buffer))
        alias = Path(buffer.value)
        if alias == original:
            self.skipTest("This volume did not supply a distinct 8.3 alias")
        self.assertTrue(alias.samefile(original))
        report = reconcile(self.host, "demo", [alias])
        self.assertEqual(report["deliveries"][0]["readback"], "MATCH")
        self.assertEqual(report["findings"], [])

    def test_stale_state_and_removed_delivery_folder(self):
        write_json(self.task / "state.json", read_json(self.events[0])["data"]["state"], replace=True)
        trace, = (self.task / "deliveries").iterdir()
        trace.rename(self.host / "aside")
        report = self.review()
        self.assertIn("STATE_MISMATCH", codes(report))
        self.assertIn("DELIVERY_MISSING_FILE", codes(report))
        self.assertEqual(report["deliveries"][0]["delivery_id"], trace.name)

    def test_attempt_and_agent_issues_keep_local_and_task_relative_paths(self):
        attempt = sorted((self.task / "attempts").iterdir())[0]
        (attempt / "result.json").unlink()
        agent, = (self.task / "agent-runs").iterdir()
        (agent / "response.json").unlink()
        report = self.review()
        self.assertIn("result.json", [i["file"] for i in report["attempts"][0]["issues"]])
        files = {i["file"] for i in report["findings"]}
        self.assertIn(f"attempts/{attempt.name}/result.json", files)
        self.assertIn(f"agent-runs/{agent.name}/response.json", files)
        self.assertEqual(report["attempts"][0]["source_verdict"], "FAIL")
        self.assertIsNone(report["attempts"][0]["received_verdict"])

    def test_unselected_delivery_and_missing_end(self):
        self.events[-1].unlink()
        report = reconcile(self.host, "demo", [self.host / "unrelated"])
        self.assertIn("DELIVERY_MISSING_EVENT", codes(report))
        self.assertIn("UNMATCHED_DESTINATION", codes(report))
        self.assertEqual(report["deliveries"][0]["readback"], "NOT_REQUESTED")
