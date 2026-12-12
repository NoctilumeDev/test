"""Read saved records in either language without rerunning or changing them."""

import copy
import json
from pathlib import Path
import unittest

from yanji import records


class RecordViewTests(unittest.TestCase):
    def both(self, value, kind):
        saved = copy.deepcopy(value)
        views = []
        for lang in ("zh", "en"):
            view = records.describe(value, language=lang)
            self.assertEqual(view["record_type"], kind)
            self.assertEqual(view["language"], lang)
            self.assertEqual(view["schema_version"], "yanji-record-view/1")
            self.assertEqual(view["original"], saved)
            self.assertEqual(json.loads(records.dumps(view)), view)
            self.assertEqual(value, saved)
            views.append(view)
        localized = {"language", "description", "field_notes"}
        self.assertEqual(*(dict((k, v) for k, v in view.items() if k not in localized) for view in views))
        self.assertNotEqual(views[0]["description"], views[1]["description"])
        self.assertNotRegex(records.dumps(views[1]["field_notes"]), r"[\u4e00-\u9fff]")
        return views[0]

    def test_contract_keeps_user_words_and_has_no_verdict(self):
        path = Path(__file__).parents[1] / "src/yanji/data/ledger/contract.json"
        before = path.read_bytes()
        contract = json.loads(before)
        view = self.both(contract, "contract")
        self.assertEqual(view["result"], {})
        self.assertEqual(view["identifiers"], {"id": contract["id"], "version": contract["version"]})
        self.assertEqual(view["original"]["goal"], contract["goal"])
        self.assertIn("obligations", view["field_notes"])
        self.assertEqual(path.read_bytes(), before)
        view["original"]["obligations"].clear()
        self.assertEqual(contract, json.loads(before))

    def test_foreign_json_cannot_supply_a_verdict_or_filename_identity(self):
        for raw in (None, 0, False, [], "PASS", [1, {"状态": "ok"}], {},
                    {"status": "PASS", "m_verdict": "FAIL", "task_id": "用户给的名字", "source": ["A"]}):
            with self.subTest(raw=raw):
                view = self.both(raw, "unknown")
                self.assertEqual(view["result"], {})
                self.assertEqual(view["identifiers"], {})
                self.assertIsNone(view["source"]["input"])
                receipt = records.describe(raw, source=Path("missing") / "receipt.json")
                self.assertEqual(receipt["record_type"], "unknown")
                self.assertEqual(receipt["source"]["input"], str(Path("missing") / "receipt.json"))

    def test_source_report_and_received_value_remain_distinct(self):
        report = {"report_kind": "ACCEPTANCE", "schema_version": "0.1", "acceptance_id": "d",
                  "verdict": "FAIL", "rule_results": [{"status": "FAIL"}], "missing_evidence": ["bank"]}
        view = self.both(report, "acceptance_report")
        self.assertEqual(view["source"]["record_version"], "0.1")
        self.assertEqual(view["result"]["verdict"], "FAIL")
        self.assertEqual(view["missing"]["missing_evidence"], ["bank"])
        self.assertIn("created_at", view["missing"]["absent_fields"])
        self.assertEqual(view["timestamps"], {})
        received = self.both({"task_id": "t", "delivery_id": "d", "destination": "out",
                              "m_verdict": "PASS", "delivery_eligible": False}, "delivery_input")
        self.assertEqual(received["result"], {"m_verdict": "PASS", "delivery_eligible": False})
        self.assertNotIn("verdict", received["result"])
        self.assertNotIn("published", received["result"])

    def test_complete_coverage_includes_failed_checks(self):
        result = {"m_verdict": "FAIL", "execution_status": "COMPLETED", "plan": {},
                  "ledger": [{"id": "x", "status": "FAIL"}],
                  "coverage": {"expected": 1, "evaluated": 1, "complete": True, "unresolved": []}}
        view = self.both(result, "check_result")
        self.assertEqual(view["result"]["m_verdict"], "FAIL")
        self.assertTrue(view["result"]["coverage"]["complete"])
        self.assertEqual(view["missing"]["unresolved"], [])
        result["coverage"] = {"complete": False, "unresolved": ["y"]}
        self.assertEqual(self.both(result, "check_result")["missing"]["unresolved"], ["y"])

    def test_top_level_pass_does_not_hide_individual_failures(self):
        ledger = [{"id": "a", "status": "FAIL", "rule_result": {"id": "first", "status": "FAIL"}},
                  {"id": "b", "status": "PASS", "rule_result": {"id": "second", "status": "FAIL"}}]
        result = {"m_verdict": "PASS", "coverage": {"complete": True}, "ledger": ledger, "plan": {}}
        view = self.both(result, "check_result")
        self.assertEqual(view["result"]["m_verdict"], "PASS")
        self.assertEqual(view["result"]["checks"], ledger)
        self.assertNotIn("delivery_eligible", view["result"])

    def test_disagreeing_check_ids_stay_separate(self):
        coordinates = [{"check_id": "x", "attempt_id": "one"}, {"check_id": "y", "attempt_id": "two"}]
        request = {"observation_specs": [{"coordinates": item} for item in coordinates]}
        view = self.both({"plan": request, "ledger": [], "coverage": {}}, "check_result")
        self.assertEqual(view["identifiers"]["checks"], coordinates)
        self.assertNotIn("attempt_id", view["identifiers"])
        report = {"report_kind": "ACCEPTANCE", "rule_results": [], "subject": {"version": "v"},
                  "plan": {"id": "p", "version": "r"}}
        self.assertEqual(self.both(report, "acceptance_report")["identifiers"],
                         {"subject": report["subject"], "plan": report["plan"]})

    def test_empty_null_and_missing_are_different(self):
        base = {"report_kind": "ACCEPTANCE", "rule_results": [], "verdict": None}
        missing = self.both(base, "acceptance_report")
        self.assertIsNone(missing["result"]["verdict"])
        self.assertNotIn("verdict", missing["missing"]["absent_fields"])
        self.assertNotIn("missing_evidence", missing["missing"])
        empty = self.both({**base, "missing_evidence": []}, "acceptance_report")
        self.assertEqual(empty["missing"]["missing_evidence"], [])

    def test_receipts_do_not_prove_export_and_keep_request_time_separate(self):
        request = {"created_at": "earlier", "task_id": "t", "attempt_id": "a", "tools_sha256": "tool",
                   "candidate_sha256": "requested", "contract_sha256": "contract"}
        self.both(request, "check_request")
        base = {"candidate": {"sha256": "listed"}, "request": request, "m_verdict": "PASS"}
        self.both({**base, "files": {}, "tools_sha256": "tool"}, "check_receipt")
        receipt = self.both({**base, "request_sha256": "r", "delivery_eligible": True,
                             "created_at": "later"}, "delivery_receipt")
        self.assertEqual(receipt["timestamps"], {"created_at": "later", "request": {"created_at": "earlier"}})
        self.assertEqual(receipt["identifiers"]["candidate"]["sha256"], "listed")
        self.assertEqual(receipt["identifiers"]["request"]["candidate_sha256"], "requested")
        self.assertNotIn("published", receipt["result"])
        failed = self.both({"task_id": "t", "delivery_id": "d", "destination": "out", "status": "ERROR",
                            "published": False, "error": "OSError"}, "delivery_outcome")
        self.assertEqual(failed["result"], {"status": "ERROR", "published": False, "error": "OSError"})

    def test_what_the_checker_observed_cannot_become_a_verdict(self):
        obs = {"facts": {"paid": True}, "fact_validity": {"paid": False}, "execution_complete": False,
               "raw_evidence": []}
        self.assertEqual(self.both(obs, "observation")["result"], {"execution_complete": False})
        self.assertEqual(self.both({"bank": obs}, "observations")["result"]["checks"][0]["check_id"], "bank")
        evidence = {"source": "yanji-observer/1", "evidence_type": "t", "facts": {}, "metadata": {},
                    "captured_at": "request-time"}
        view = self.both(evidence, "evidence")
        self.assertEqual(view["source"]["declared_source"], "yanji-observer/1")
        self.assertEqual(view["timestamps"], {"captured_at": "request-time"})
        self.assertIn("请求", view["field_notes"]["captured_at"])
        self.assertEqual(view["result"], {})

    def test_event_order_is_local_and_nested_result_is_not_an_event_verdict(self):
        event = {"sequence": 4, "previous_sha256": "p", "kind": "DELIVERY_FINISHED",
                 "data": {"m_verdict": "PASS"}}
        view = self.both(event, "event")
        self.assertIn("任务", view["field_notes"]["sequence"])
        self.assertEqual(view["result"], {})

    def test_demo_keeps_the_first_failure_and_diagnosis_limits(self):
        demo = {"kind": "scripted-agent-protocol-demo-with-real-sqlite-verification",
                "broken": {"m_verdict": "FAIL"}, "repaired": {"m_verdict": "PASS"}}
        runs = self.both(demo, "demo")["result"]["runs"]
        self.assertEqual([r["m_verdict"] for r in runs], ["FAIL", "PASS"])
        diagnosis = {"kind": "real-sqlite-controlled-diagnosis-and-counterexamples",
                     "results": {"normal": {"m_verdict": "PASS"}}, "note": "诊断通过，故障仍在。"}
        summary = self.both(diagnosis, "diagnosis_demo")
        self.assertEqual(summary["result"]["note"], diagnosis["note"])
        self.assertIn("仍有错误", summary["description"])

    def test_reconciliation_never_grants_a_verdict_or_approval(self):
        report = {"schema_version": "yanji-reconciliation/1", "task_id": "t", "generated_at": "then",
                  "scope": {}, "progress": {}, "attempts": [], "deliveries": [], "agent_runs": [],
                  "findings": [{"source": "FAIL", "received": "PASS"}], "limits": ["No external readback."]}
        view = self.both(report, "reconciliation")
        self.assertEqual(view["timestamps"], {"generated_at": "then"})
        self.assertEqual(view["identifiers"], {"task_id": "t"})
        self.assertEqual(view["result"]["findings"], report["findings"])
        self.assertEqual(view["result"]["limits"], report["limits"])
        self.assertNotIn("m_verdict", view["result"])
        self.assertNotIn("delivery_eligible", view["result"])
        self.assertEqual(view["missing"]["absent_fields"], [])
        del report["deliveries"]
        report["findings"] = []
        self.assertEqual(self.both(report, "reconciliation")["missing"]["absent_fields"], ["deliveries"])
        self.both({"schema_version": "yanji-reconciliation/2", "findings": []}, "unknown")

    def test_description_keeps_the_planned_count_and_missing_rows(self):
        raw = {"m_verdict": "PASS", "plan": {}, "execution_status": "COMPLETED",
               "ledger": [{"id": str(i), "status": "PASS"} for i in range(31)],
               "coverage": {"expected": 39, "unresolved": list(range(31, 39))}}
        view = self.both(raw, "check_result")
        for lang in ["en", "zh"]:
            text = records.describe(raw, language=lang)["description"]
            self.assertIn("31", text)
            self.assertIn("39", text)
        self.assertIn("不能据此确认全部通过", view["description"])
        self.assertEqual(len(view["missing"]["unresolved"]), 8)

    def test_process_exit_agent_reply_and_permission_are_not_verdicts(self):
        for kind, raw in [
            ("process", dict(command=[], pid=1, returncode=0, timed_out=False, stdout_sha256="d")),
            ("agent_reply", {"action": "candidate"}),
            ("revision_authorization", dict(proposal_id="p", task_id="t", proposal_sha256="h",
                                            decisions=[], signature="unverified", issued_at=0)),
            ("plan", dict(plan_kind="ACCEPTANCE", plan_id="p", assertions=[], seal={}))]:
            view = self.both(raw, kind)
            self.assertFalse({"verdict", "m_verdict", "delivery_eligible"}.intersection(view["result"]))
        self.assertEqual(self.both({"action": "candidate", "verdict": "PASS"}, "unknown")["result"], {})

    def test_event_references_both_digests_without_assuming_the_verdict(self):
        raw = dict(sequence=9, kind="DELIVERY_FINISHED", previous_sha256="p",
                   data=dict(delivery_id="d", source_sha256="a", received_sha256="b"))
        view = self.both(raw, "event")
        self.assertEqual(view["identifiers"]["data"], raw["data"])
        self.assertIn("received_sha256", view["field_notes"])
        self.assertEqual(view["result"], {})

    def test_format_changes_no_machine_fields(self):
        value = {"z": "验迹", "a": [False, None]}
        text = records.dumps(value)
        self.assertTrue(text.startswith('{\n  "z": "验迹"'))
        self.assertEqual(json.loads(text), value)
        with self.assertRaises(ValueError):
            records.dumps({"number": float("nan")})
        with self.assertRaises(ValueError):
            records.describe({}, language="xx")
