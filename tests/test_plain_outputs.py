"""Check what people actually read in both languages."""
import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from yanji.__main__ import main
from yanji.human import render_report


class PlainOutputTests(unittest.TestCase):
    def cli(self, *args):
        output = io.StringIO()
        with redirect_stdout(output):
            code = main(list(args))
        return code, output.getvalue()

    def test_read_errors_say_nothing_about_delivery(self):
        with TemporaryDirectory() as root:
            for command in (["records", "--input", str(Path(root) / "missing.json")],
                            ["--store", root, "reconcile", "--task", "missing"]):
                for lang in ("zh", "en"):
                    code, text = self.cli(*command, "--human", "--lang", lang)
                    self.assertNotEqual(code, 0)
                    self.assertNotIn("交付", text)
                    self.assertNotIn("delivery", text.lower())
                    code, text = self.cli(*command, "--lang", lang)
                    self.assertNotEqual(code, 0)
                    self.assertNotIn("delivery_eligible", json.loads(text))
            self.assertEqual(list(Path(root).iterdir()), [])

    def test_saved_report_keeps_disagreement_and_export_visible(self):
        report = {
            "schema_version": "yanji-reconciliation/1", "task_id": "example",
            "progress": {"last_read_at": "2026-12-01T12:34:56Z"}, "generated_at": "2026-12-01T12:35:00Z",
            "agent_runs": [], "attempts": [],
            "deliveries": [{"delivery_id": "export", "source_verdict": "FAIL", "received_verdict": "PASS",
                            "published": True, "readback": "MATCH", "status": "DELIVERED"}],
            "findings": [{"code": "MISMATCH", "file": "received.json", "delivery_id": "export",
                          "zh": "两份记录不一致。", "en": "The records disagree."}],
        }
        with TemporaryDirectory() as root:
            src = Path(root) / "snapshot.json"
            src.write_text(json.dumps(report), encoding="utf-8")
            original = src.read_bytes()
            for lang, title, saved, detail in (
                    ("zh", "程序已经导出", "保存的对账报告", "第 1 次交付：两份记录不一致"),
                    ("en", "exported anyway", "saved report", "Delivery 1 — The records disagree")):
                code, text = self.cli("explain", "--input", str(src), "--lang", lang, "--details")
                self.assertEqual(code, 0, text)
                self.assertIn(title, text.splitlines()[0])
                for term in (saved, detail, "FAIL", "PASS", "received.json", report["generated_at"],
                             report["progress"]["last_read_at"]):
                    self.assertIn(term, text)
            self.assertEqual(src.read_bytes(), original)

    def test_delivery_input_and_error_after_export_are_distinct(self):
        base = {"delivery_id": "export-01", "task_id": "example", "destination": "example-folder"}
        for lang, received, exported in (("zh", "交付系统收到", "文件已导出"),
                                         ("en", "delivery system received", "recorded an export")):
            text = render_report({**base, "m_verdict": "PASS"}, language=lang)
            self.assertIn(received, text.splitlines()[0])
            self.assertIn("PASS", text.splitlines()[0])
            self.assertIn("export-01", text)
            text = render_report({**base, "status": "ERROR", "error": "OSError", "published": True}, language=lang)
            self.assertIn(exported, text.splitlines()[0])
            self.assertIn("OSError", text)
            self.assertIn("example-folder", text)
