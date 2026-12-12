"""Check both report languages against the same real SQLite records."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from yanji import examples, method_examples
from yanji.human import render_attempt, render_file, render_report
from yanji.report_evidence import RecordMismatch, load_attempt
from yanji.workflow import Product


def read(path):
    return json.loads(path.read_bytes())


class SavedReports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.root = Path(folder.name)
        cls.demo = cls.root / "demo"
        cls.summary = examples.demo(cls.demo)
        attempts = cls.demo / "host" / "demo" / "attempts"
        cls.failed = attempts / cls.summary["broken"]["request"]["attempt_id"]
        cls.fixed = attempts / cls.summary["repaired"]["request"]["attempt_id"]

    def test_same_facts_both_languages_without_running_the_checks(self):
        def files():
            return {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.failed.rglob("*") if p.is_file()}

        original = files()
        with patch("yanji.proof.evaluate", side_effect=AssertionError("must not run verification")), \
             patch("yanji.workflow.evaluate", side_effect=AssertionError("must not rerun checks")):
            zh = render_attempt(self.failed)
            en = render_attempt(self.failed, language="en")
            details = render_attempt(self.failed, details=True)
        self.assertEqual(files(), original)
        self.assertTrue(zh.startswith("验收未通过（FAIL）"))
        self.assertIn("应转 125，实际转了 250", zh)
        self.assertIn("付款方少了 125，收款方没有收到钱", zh)
        self.assertIn("原定 6 项，4 项通过，2 项未通过，0 项尚未判断", zh)
        self.assertIn("charged 250 instead of 125", en)
        self.assertIn("still short 125", en)
        self.assertIn("4 passed, 2 failed, 0 unresolved", en)
        request = read(self.failed / "request.json")
        report = read(self.failed / "acceptance/acceptance-report.json")
        for text in (zh, en):
            for item in ("1000 → 750", "0 → 250", "1000 → 875", "0 → 0", self.failed.name,
                         request["candidate_sha256"][:12], request["created_at"], report["created_at"]):
                self.assertIn(item, text)
        self.assertIn(request["candidate_sha256"], details)
        for case in ("concurrent", "rollback", "lost_ack", "normal"):
            self.assertIn("checks/domain/" + case + "/snapshot.json", details)

    def test_different_versions_and_live_operation(self):
        zh = render_attempt(self.fixed)
        self.assertIn("6 项通过，0 项未通过", zh)
        self.assertIn("1000 → 875", zh)
        self.assertIn("0 → 125", zh)
        self.assertIn("1000 → 1000", zh)
        self.assertIn("没有重新运行实验", zh)
        for language, footer in (("zh", "本说明只读记录"), ("en", "This view only reads records")):
            summary = render_report(self.summary, language=language, demo_root=self.demo, operation="demo")
            self.assertIn("1000 → 750", summary)
            self.assertIn("1000 → 1000", summary)
            self.assertNotIn(footer, summary)
            result = self.summary["broken"]
            live = render_report(result, language=language, operation="verify",
                                 bound=load_attempt(self.failed, live=result))
            self.assertIn("1000 → 750", live)
            self.assertNotIn(footer, live)
        with self.assertRaises(RecordMismatch):
            load_attempt(self.failed, live=self.summary["repaired"])

    def test_flags_alone_supply_no_transfer_amount(self):
        text = render_file(self.failed / "result.json")
        self.assertIn("FAIL", text)
        self.assertNotIn("实际转了 250", text)
        self.assertNotIn("1000 → 750", text)
        self.assertIn("原验收报告生成时间  未记录", text)

    def test_modified_original_is_reported(self):
        copied = shutil.copytree(self.failed, self.root / "modified" / self.failed.name)
        path = copied / "checks/domain/concurrent/snapshot.json"
        path.write_bytes(b"{}")
        with self.assertRaisesRegex(RecordMismatch, "concurrent/snapshot.json"):
            render_attempt(copied)

    def test_saved_verdict_conflict_survives_a_new_local_receipt(self):
        copied = shutil.copytree(self.failed, self.root / "conflict" / self.failed.name)
        result, receipt = copied / "result.json", copied / "receipt.json"
        changed = read(result)
        changed["m_verdict"] = "PASS"
        result.write_text(json.dumps(changed), encoding="utf-8")
        updated = read(receipt)
        updated["files"]["result.json"] = hashlib.sha256(result.read_bytes()).hexdigest()
        updated["m_verdict"] = "PASS"
        receipt.write_text(json.dumps(updated), encoding="utf-8")
        with self.assertRaisesRegex(RecordMismatch, "acceptance-report.json=FAIL, result.json=PASS"):
            render_attempt(copied)

    def test_partial_record_does_not_change_the_expected_total(self):
        data = {"m_verdict": "PENDING", "coverage": {"expected": 39},
                "ledger": [{"id": str(i), "status": "PASS"} for i in range(31)]}
        text = render_report(data)
        self.assertIn("原定 39 项，只能看到 31 条记录，少了 8 条", text)
        self.assertNotIn("未运行", text)
        self.assertIn("8 missing results", render_report(data, language="en"))

    def test_diagnosis_counts_and_missing_readings(self):
        host = self.root / "diagnosis"
        product = Product(host)
        for task in ("normal", "missing-mechanism"):
            example = method_examples.sample(self.root / task, task)
            product.create(task, read(Path(example["contract"])), Path(example["workspace"]))
            result = product.verify(task)
            path = host / task / "attempts" / result["request"]["attempt_id"]
            zh, en = render_attempt(path), render_attempt(path, language="en")
            self.assertIn("不等于程序已修好", zh)
            self.assertIn("does not mean the program is fixed", en)
            if task == "normal":
                self.assertTrue(zh.startswith("原因排查通过"))
                self.assertTrue(en.startswith("Diagnosis passed"))
                self.assertIn("83 项相符，4 项不符，0 项尚未判断", zh)
                self.assertIn("4 predictions", en)
                self.assertIn("请求送达 2 次，余额 14，入账 2 次", zh)
                self.assertIn("balance 14, 2 entries", en)
                self.assertNotIn("4 failed", en)
            else:
                self.assertIn("PENDING", zh.splitlines()[0])
                self.assertIn("65 项相符，2 项不符，20 项尚未判断", zh)
                self.assertIn("65 matched, 2 did not match, 20 unresolved", en)
                self.assertIn("入账条数未记录", zh)
                self.assertIn("entry count unavailable", en)
                self.assertNotIn("余额 14，入账 2 次", zh)
