"""Presentation preserves actual check results, read-only behavior and CLI status."""
import contextlib
import copy
import io
import json
import re
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from yanji import proof
from yanji.__main__ import main
from yanji.contract import contract_digest
from yanji.human import render_error, render_file, render_report
from yanji.sample_text import EN_TEXT


def requirements():
    return {"schema_version": 1, "id": "count-check", "version": 1,
            "goal": "Retain every input occurrence", "scope": "One input: [2, 1, 1]",
            "assumptions": ["The recorded count is valid"], "exclusions": ["Other inputs"],
            "controls": [], "open_questions": [], "artifact": {"entrypoint": "candidate.json"},
            "checks": [{"id": "count", "adapter": {"kind": "builtin", "domain": "ledger"}}],
            "obligations": [
                {"id": "item-count", "kind": "invariant", "statement": "Keep all three input occurrences",
                 "left": {"check": "count", "path": "/facts/count"}, "operator": "eq", "right": 3},
                {"id": "finished", "kind": "closure", "statement": "The fixed input was checked",
                 "left": {"check": "count", "path": "/facts/finished"}, "operator": "eq", "right": True}]}


def frozen_request(contract):
    return {"task_id": "task", "attempt_id": "attempt-001", "candidate_sha256": "a" * 64,
            "contract_sha256": contract_digest(contract), "tools_sha256": "b" * 64,
            "created_at": "2026-12-07T00:00:00Z"}


def observed(count=2):
    return {"count": {"facts": {"count": count, "finished": True},
                      "fact_validity": {"count": True, "finished": True}, "execution_complete": True}}


def call(*args):
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        code = main(list(map(str, args)))
    return code, output.getvalue()


class HumanRecordTests(unittest.TestCase):
    def test_demo_starts_with_separate_recorded_outcomes_without_inventing_a_verdict(self):
        value = {"broken": {"m_verdict": "FAIL"}, "repaired": {"m_verdict": "PASS"},
                 "delivery": {"destination": "/saved/export", "receipt": {"m_verdict": "PASS"}}}
        original = copy.deepcopy(value)
        for language in ("zh", "en"):
            text = render_report(value, language=language)
            first = text.splitlines()[0]
            self.assertIn("FAIL", first)
            self.assertIn("PASS", first)
            self.assertIn("记录显示已导出" if language == "zh" else "recorded as exported", first)
            self.assertIn("/saved/export", text)
            self.assertIn("修改前的记录" if language == "zh" else "Before the change:\n", text)
            missing = render_report({"broken": value["broken"]}, language=language).splitlines()[0]
            self.assertIn("记录未说明" if language == "zh" else "not recorded", missing)
            self.assertNotIn("未交付" if language == "zh" else "not delivered", missing)
            eligible_only = render_report({"broken": value["broken"], "delivery": {"delivery_eligible": True}}, language=language).splitlines()[0]
            self.assertNotIn("记录显示已导出" if language == "zh" else "recorded as exported", eligible_only)
        self.assertEqual(value, original)
        self.assertNotIn("m_verdict", value)

    def test_method_demo_starts_with_diagnosis_scope_not_a_repair_claim(self):
        value = {"kind": "real-sqlite-controlled-diagnosis-and-counterexamples",
                 "results": {"normal": {"m_verdict": "PASS"}, "missing-mechanism": {"m_verdict": "PENDING"}}}
        for language in ("zh", "en"):
            text = render_report(value, language=language)
            first = text.splitlines()[0]
            self.assertIn("原因排查" if language == "zh" else "diagnosis result", first)
            self.assertIn("不等于程序已修好" if language == "zh" else "does not mean the program is fixed", first)
            self.assertIn("PASS", text)
            self.assertIn("PENDING", text)
            self.assertIn("missing-mechanism", text)

    def test_requirements_changes_and_original_goal_stay_visible_on_later_pass(self):
        old = requirements()["obligations"][0]
        new = copy.deepcopy(old)
        new["right"] = 2
        value = {"m_verdict": "PASS", "revision": 2, "original_goal": "Keep all three original input occurrences",
                 "original_commitments_changed": True, "completion_scope": "current_frozen_contract_only",
                 "authorized_changes": [{"changes": [
                     {"path": "/obligations/item-count", "required_action": "replace", "before": old, "after": new},
                     {"path": "/obligations/no-duplicates", "required_action": "retire",
                      "before": {"statement": "Reject duplicate entries"}, "after": None}]}]}
        original = copy.deepcopy(value)
        for language in ("zh", "en"):
            text = render_report(value, language=language)
            self.assertIn(value["original_goal"], text)
            self.assertIn("/obligations/no-duplicates", text)
            self.assertIn("Reject duplicate entries", text)
            changed = next(line for line in text.splitlines() if "/obligations/item-count" in line)
            self.assertIn("3", changed)
            self.assertIn("2", changed)
            self.assertIn("原任务要求已经改动" if language == "zh" else "original requirements changed", text)
            self.assertIn("记录中这一版" if language == "zh" else "version in this record", text)
            self.assertNotIn("Current requirements revision", text)
        self.assertEqual(value, original)

    def test_proposals_and_authorizations_show_changes_decisions_and_existing_times(self):
        proposal = {"proposal_id": "proposal-one", "created_at": 1700000000, "expires_at": 1700003600,
                    "changes": [{"change_id": "change-one", "required_action": "retire",
                                 "path": "/obligations/old", "before": {"statement": "Keep the old requirement"}, "after": None}]}
        authorization = {"proposal_id": "proposal-one", "issued_at": 1700000100, "expires_at": 1700000900,
                         "decisions": [{"change_id": "change-one", "action": "retire", "reason": "The operator approved this removal"}]}
        for language in ("zh", "en"):
            text = render_report(proposal, language=language)
            self.assertIn("/obligations/old", text)
            self.assertIn("Keep the old requirement", text)
            self.assertIn("1700000000", text)
            self.assertIn("1700003600", text)
            text = render_report(authorization, language=language)
            for item in ("change-one", "The operator approved this removal", "1700000100", "1700000900"):
                self.assertIn(item, text)
            self.assertIn("不是修改或交付完成" if language == "zh" else "not completed changes or delivery", text)

    def test_observation_errors_and_unknowns_are_not_hidden_or_rejudged(self):
        value = {"verdict": "PASS", "rule_results": [
            {"id": "observation-error", "severity": "OBSERVATION", "status": "ERROR"},
            {"id": "observation-missing", "severity": "OBSERVATION", "status": "NOT_EVALUATED"},
            {"id": "competing-prediction", "severity": "OBSERVATION", "status": "FAIL"}]}
        for language in ("zh", "en"):
            text = render_report(value, language=language)
            self.assertIn("PASS", text.splitlines()[0])
            self.assertIn("[observation-error]", text)
            self.assertIn("[observation-missing]", text)
            self.assertNotIn("[competing-prediction]", text)
            self.assertNotIn("Needs review", text)
        self.assertEqual(value["verdict"], "PASS")

    def test_sample_english_is_an_exact_display_translation_without_changing_requirements(self):
        path = Path(__file__).resolve().parents[1] / "src/yanji/data/ledger/contract.json"
        value = json.loads(path.read_text(encoding="utf-8"))
        before = copy.deepcopy(value)
        text = render_report(value, language="en")
        self.assertIn(EN_TEXT[value["goal"]], text)
        self.assertIn(EN_TEXT[value["scope"]], text)
        self.assertNotIn(value["goal"], text)
        self.assertEqual(value, before)

    def test_saved_history_attempts_show_failures_and_passes_without_following_archives(self):
        path = Path(__file__).resolve().parents[1] / "results/2026-12-07/summary.json"
        value = json.loads(path.read_text(encoding="utf-8"))
        for language in ("zh", "en"):
            with patch.object(Path, "read_bytes", side_effect=AssertionError("must not open archives")):
                text = render_report(value, language=language)
            for attempt in value["attempts"]:
                self.assertIn(attempt["name"], text)
                self.assertIn(attempt["request"]["run_id"], text)
                self.assertIn(attempt["request"]["candidate_sha256"][:12], text)
            self.assertIn("2026-12-07", text)
            self.assertEqual(len(re.findall(r"[(（]FAIL[)）]", text)), 2)
            self.assertEqual(len(re.findall(r"[(（]PASS[)）]", text)), 3)
            self.assertIn("[concurrent_idempotent]", text)
            self.assertIn("[rollback_atomic]", text)

    def test_unrecognized_format_is_not_described_as_missing_evidence(self):
        for language, expected in (("zh", "不能解释这种记录格式"), ("en", "format is not supported")):
            text = render_report({"unknown_wrapper": {"m_verdict": "FAIL"}}, language=language)
            self.assertIn(expected, text)
            self.assertNotIn("No check result is included", text)
            self.assertNotIn("本记录未提供检查结论", text)

    def test_real_M_failure_keeps_values_and_does_not_evaluate_again(self):
        contract = requirements()
        with tempfile.TemporaryDirectory() as directory:
            bundle = Path(directory) / "acceptance"
            result = proof.evaluate(contract, frozen_request(contract), observed(), bundle)
            original = copy.deepcopy(result)
            report_path = bundle / "acceptance-report.json"
            raw = report_path.read_bytes()
            with patch("yanji.proof.evaluate", side_effect=AssertionError("must not evaluate")), \
                 patch("yanji.proof.evaluate_acceptance", side_effect=AssertionError("must not judge")):
                for language in ("zh", "en"):
                    text = render_report(result, contract=contract, language=language)
                    self.assertIn("FAIL", text.splitlines()[0])
                    self.assertIn("Keep all three input occurrences", text)
                    self.assertIn("[item-count]", text)
                    count_line = next(line for line in text.splitlines() if "[item-count]" in line)
                    self.assertIn("2", count_line)
                    self.assertIn("3", count_line)
                    self.assertIn(contract["scope"], text)
                    self.assertIn("Other inputs", text)
                    direct = render_file(report_path, language=language)
                    self.assertIn("FAIL", direct.splitlines()[0])
                    self.assertIn("/facts/count", direct)
            self.assertEqual(result, original)
            self.assertEqual(report_path.read_bytes(), raw)

    def test_pending_and_rule_error_remain_distinct_in_both_languages(self):
        contract = requirements()
        pending = proof.evaluate(contract, frozen_request(contract), {})
        contract["obligations"][0]["operator"] = "lt"
        error = proof.evaluate(contract, frozen_request(contract), observed("not-a-number"))
        self.assertEqual(pending["m_verdict"], "PENDING")
        self.assertEqual(error["m_verdict"], "INCONCLUSIVE")
        for language in ("zh", "en"):
            with self.subTest(language=language):
                missing = render_report(pending, language=language)
                invalid = render_report(error, language=language)
                self.assertIn("PENDING", missing.splitlines()[0])
                self.assertIn("NOT_EVALUATED", missing)
                self.assertNotIn("false", missing)
                self.assertIn("INCONCLUSIVE", invalid.splitlines()[0])
                self.assertIn("ERROR", invalid)
                self.assertIn("not-a-number", invalid)

    def test_completed_checks_with_an_invalid_fact_are_pending_not_unfinished(self):
        contract = requirements()
        observations = observed()
        observations["count"]["fact_validity"]["count"] = False
        result = proof.evaluate(contract, frozen_request(contract), observations)
        self.assertEqual(result["execution_status"], "COMPLETED")
        self.assertEqual(result["m_verdict"], "PENDING")
        self.assertEqual(result["ledger"][0]["status"], "NOT_EVALUATED")
        original = copy.deepcopy(result)
        for language, explanation in (("zh", "证据不够，暂时不能确认是否通过"),
                                       ("en", "We don't have enough evidence yet")):
            for details in (False, True):
                text = render_report(result, contract=contract, language=language, details=details)
                self.assertIn(explanation, text.splitlines()[0])
                self.assertIn("COMPLETED", text)
                self.assertIn("[item-count]", text)
                self.assertIn("NOT_EVALUATED", text)
                for inaccurate in ("检查未完成", "检查尚未完成", "任务未完成", "检查没有完整执行",
                                   "checks are incomplete", "Checks are incomplete", "checks did not finish", "task did not complete"):
                    self.assertNotIn(inaccurate, text)
                if not details:
                    self.assertEqual(text.count(explanation), 1)
        self.assertEqual(result, original)

    def test_missing_method_readings_group_real_M_rows_without_hiding_scope(self):
        from yanji.method_examples import sample
        with tempfile.TemporaryDirectory() as directory:
            example = sample(Path(directory) / "sample")
            contract = json.loads(Path(example["contract"]).read_text(encoding="utf-8"))
        request = frozen_request(contract)
        experiment = contract["experiments"][0]
        environment = {item["path"].rsplit("/", 1)[-1]: item["expected"]
                       for item in experiment["environment"] if item["path"].startswith("/environment/")}
        facts = {"run_count": 4}
        for trial in ("first", "second"):
            for arm in ("baseline", "intervention"):
                repeats = 1 if arm == "baseline" else 2
                facts[f"{trial}_{arm}"] = {
                    "candidate_sha256": request["candidate_sha256"], "attempt_id": request["attempt_id"],
                    "tools_sha256": request["tools_sha256"], "environment": environment,
                    "input": {"amount": 7, "currency": "CNY", "initial_balance": 0, "replays": repeats},
                    "runtime": {"exit_code": 0}, "outcome": {"balance": 7 * repeats, "ledger_matches_rows": True},
                    "mechanism": {}}
        result = proof.evaluate(contract, request, {"sqlite": {
            "facts": facts, "fact_validity": {key: True for key in facts}, "execution_complete": True}})
        self.assertEqual(result["m_verdict"], "PENDING")
        self.assertEqual(result["execution_status"], "COMPLETED")
        missing = [row for row in result["ledger"] if row["status"] == "NOT_EVALUATED"]
        self.assertEqual(len(missing), 20)
        self.assertEqual({row["rule_result"].get("severity") for row in missing}, {"OBSERVATION", "HARD", None})
        original = copy.deepcopy(result)
        for language in ("zh", "en"):
            with patch("yanji.proof.evaluate", side_effect=AssertionError("reading must not evaluate")):
                brief = render_report(result, contract=contract, language=language)
                detailed = render_report(result, contract=contract, language=language, details=True)
            groups = [line for line in brief.splitlines() if "(NOT_EVALUATED)" in line or "（NOT_EVALUATED）" in line]
            self.assertEqual(len(groups), 4)
            self.assertTrue(all("5" in line and "MISSING_PATH" in line for line in groups))
            for trial in (("第一轮", "第二轮") if language == "zh" else ("first", "second")):
                for arm in (("对照组", "实验组") if language == "zh" else ("control", "changed-condition group")):
                    self.assertTrue(any(trial in line and arm in line for line in groups))
            if language == "zh":
                self.assertIn("请求送达总次数", detailed)
                self.assertNotIn("请求重复次数", detailed)
                self.assertNotIn("第 first 轮", brief)
                self.assertNotIn("。:", brief)
                for trial in ("first", "second"):
                    for arm in ("baseline", "intervention"):
                        self.assertIn(f"[replay/{trial}/{arm}]", detailed)
            self.assertIn("同一请求对应的入账条数" if language == "zh" else "number of credit entries for the same request", brief)
            self.assertIn("20 个检查项" if language == "zh" else "20 checks", brief)
            self.assertIn("--details", brief)
            self.assertIn("COMPLETED", brief)
            self.assertNotIn("尚未比较" if language == "zh" else "not compared yet", brief)
            for row in missing:
                self.assertNotIn(row["id"], brief)
                line = next(line for line in detailed.splitlines() if f"[{row['id']}]" in line)
                self.assertIn("NOT_EVALUATED", line)
                if "severity" in row["rule_result"]:
                    self.assertIn("severity=" + row["rule_result"]["severity"], line)
                else:
                    self.assertNotIn("severity=", line)
                self.assertIn(row["rule_result"]["left"]["path"], line)
                self.assertIn("尚未比较" if language == "zh" else "not compared yet", line)
                self.assertNotIn("要求 等于 未记录", line)
                self.assertNotIn("equals not recorded", line)
            self.assertIn("原规则要求 等于 1" if language == "zh" else "original rule requires: equals 1", detailed)
            self.assertNotIn("检查检查轮次", detailed)
            self.assertNotIn("check check attempt", detailed)
        self.assertEqual(result, original)

    def test_missing_reading_groups_do_not_merge_different_paths_reasons_or_errors(self):
        row = {"id": "missing-a", "status": "NOT_EVALUATED", "severity": "OBSERVATION",
               "operator": "eq", "explanation": "The left Evidence path is not present.",
               "left": {"kind": "EVIDENCE", "requirement_id": "check-one", "path": "/facts/a",
                        "resolution": "MISSING_PATH", "resolved": False, "value": None},
               "right": {"kind": "NONE", "resolution": "NOT_APPLICABLE", "resolved": False}}
        rows = [row, dict(row, id="missing-b")]
        for identifier, changes in (("another-path", {"path": "/facts/b"}),
                                    ("another-reason", {"resolution": "MISSING_REQUIREMENT"}),
                                    ("another-source", {"requirement_id": "check-two"})):
            rows.append(dict(row, id=identifier, left=dict(row["left"], **changes)))
        rows.append(dict(row, id="check-error", status="ERROR"))
        value = {"verdict": "PENDING", "rule_results": rows}
        original = copy.deepcopy(value)
        for language in ("zh", "en"):
            text = render_report(value, language=language)
            self.assertNotIn("[missing-a]", text)
            self.assertNotIn("[missing-b]", text)
            for identifier in ("another-path", "another-reason", "another-source", "check-error"):
                self.assertIn(f"[{identifier}]", text)
            self.assertIn("ERROR", text)
            self.assertIn("MISSING_REQUIREMENT", text)
            self.assertIn("2 个检查项" if language == "zh" else "2 checks", text)
            detailed = render_report(value, language=language, details=True)
            for row in rows:
                self.assertIn(f"[{row['id']}]", detailed)
        self.assertEqual(value, original)

    def test_acceptance_pass_reason_distinguishes_required_checks_from_observations(self):
        result = {"m_verdict": "PASS", "reasons": [{"code": "ACCEPTANCE_PASS"}],
                  "ledger": [{"id": "competing-prediction", "status": "FAIL",
                              "rule_result": {"status": "FAIL", "severity": "OBSERVATION"}}]}
        text = render_report(result, language="en")
        self.assertIn("Required evidence is available, and the checks needed to accept this result passed.", text)
        self.assertNotIn("Required evidence and checks passed", text)
        self.assertNotIn("Needs review", text)
        self.assertIn("[competing-prediction]", render_report(result, language="en", details=True))

    def test_diagnosis_pass_does_not_claim_repair_or_hide_scope(self):
        result = {"m_verdict": "PASS", "scope": "Only two registered explanations",
                  "method": {"diagnoses": [{"id": "double-credit", "scope": "One fixed SQLite input",
                      "status": "SUPPORTED", "hypotheses": [
                          {"id": "duplicate", "statement": "The request was applied twice", "status": "SUPPORTED"},
                          {"id": "once", "statement": "The request was applied once", "status": "REFUTED"}]}]},
                  "ledger": [{"id": "competing-prediction", "status": "FAIL",
                              "rule_result": {"status": "FAIL", "severity": "OBSERVATION"}}]}
        before = copy.deepcopy(result)
        for language, repair_phrase in (("zh", "不等于程序已修好"), ("en", "does not mean the program is fixed")):
            text = render_report(result, language=language)
            self.assertIn("PASS", text.splitlines()[0])
            self.assertIn(repair_phrase, text)
            self.assertIn("Only two registered explanations", text)
            self.assertIn("One fixed SQLite input", text)
            self.assertIn("REFUTED", text)
            self.assertNotIn("[competing-prediction]", text)
            self.assertNotIn("Needs review", text)
            detailed = render_report(result, language=language, details=True)
            self.assertIn("[competing-prediction]", detailed)
        self.assertEqual(result, before)

    def test_default_keeps_important_failures_details_adds_passes(self):
        contract = requirements()
        result = proof.evaluate(contract, frozen_request(contract), observed())
        result["m_verdict"] = "PASS"  # Existing fault example: do not silently fix the recorded result.
        for language in ("zh", "en"):
            brief = render_report(result, language=language)
            detailed = render_report(result, language=language, details=True)
            self.assertIn("PASS", brief.splitlines()[0])
            self.assertIn("[item-count]", brief)
            self.assertIn("FAIL", brief)
            self.assertNotIn("[finished]", brief)
            self.assertIn("[finished]", detailed)
        self.assertEqual(result["m_verdict"], "PASS")

    def test_receipt_is_not_live_readback_and_nested_output_is_readable(self):
        value = {"destination": "/not/read/by/view", "receipt": {
            "m_verdict": "PASS", "delivery_eligible": True, "created_at": "2026-12-01T00:00:00Z"}}
        for language, warning in (("zh", "未检查该目录现在的内容"), ("en", "current contents have not been checked")):
            with patch.object(Path, "read_text", side_effect=AssertionError("view must not read artifacts")):
                text = render_report(value, language=language)
            self.assertIn("/not/read/by/view", text)
            self.assertIn("PASS", text)
            self.assertIn(warning, text)
            self.assertEqual(text.count("本说明只读记录" if language == "zh" else "This view only reads records"), 1)

    def test_staged_receipt_does_not_claim_export_or_a_live_file_check(self):
        receipt = {"request_sha256": "a" * 64, "contract_revision": 1,
                   "candidate": {"root": "artifact"}, "delivery_eligible": True, "m_verdict": "PASS"}
        for language, warning in (("zh", "单凭收据无法确认文件是否已导出"),
                                  ("en", "cannot confirm that export finished")):
            text = render_report(receipt, language=language)
            self.assertIn(warning, text)
            self.assertIn("PASS", text.splitlines()[0])
            self.assertNotIn("记录显示已导出" if language == "zh" else "recorded as exported", text)

    def test_ready_processes_do_not_prove_simultaneous_debits(self):
        value = {"m_verdict": "PASS", "facts": {"concurrency_overlapped": True}}
        for language, observation in (("zh", "两个进程都已就绪且仍在运行"),
                                      ("en", "both processes were ready and still running")):
            text = render_report(value, language=language, details=True)
            self.assertIn(observation, text)
            self.assertIn("[concurrency_overlapped]", text)
            self.assertNotIn("确实并发发生" if language == "zh" else "actually overlapped", text)

    def test_unmatched_requirements_do_not_supply_fake_scope_or_meaning(self):
        contract = requirements()
        result = proof.evaluate(contract, frozen_request(contract), observed())
        contract["goal"] = "This changed goal was not checked"
        contract["obligations"][0]["statement"] = "A different meaning"
        for language in ("zh", "en"):
            text = render_report(result, contract=contract, language=language)
            self.assertNotIn(contract["goal"], text)
            self.assertNotIn("A different meaning", text)
            self.assertIn("FAIL", text)


class HumanCLITests(unittest.TestCase):
    def test_legacy_testlab_keeps_machine_result_and_failure_code(self):
        from testlab.__main__ import main as testlab_main
        result = {"m_verdict": "FAIL", "delivery_eligible": False, "execution_status": "COMPLETED"}
        args = ["run", "--candidate", "unused.py", "--contract", "unused.json", "--output", "unused"]
        for human in (False, True):
            output = io.StringIO()
            with patch("testlab.__main__.run", return_value=result), contextlib.redirect_stdout(output):
                code = testlab_main([*args, "--lang", "en", *(["--human"] if human else [])])
            self.assertEqual(code, 1)
            if human:
                self.assertIn("FAIL", output.getvalue())
            else:
                self.assertEqual(json.loads(output.getvalue()), result)

    def test_explain_is_read_only_and_does_not_construct_product(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "result.json"
            path.write_text(json.dumps({"m_verdict": "PENDING", "created_at": "2026-12-01T00:00:00Z"}), encoding="utf-8")
            before = (path.read_bytes(), path.stat().st_mtime_ns, list(root.iterdir()))
            with patch("yanji.workflow.Product", side_effect=AssertionError("must not create a store")), \
                 patch("yanji.workflow.evaluate", side_effect=AssertionError("must not recheck")):
                for options in (("--lang", "en", "explain"), ("explain", "--lang", "zh")):
                    code, text = call("--store", root / "must-not-exist", *options, "--input", path)
                    self.assertEqual(code, 0)
                    self.assertIn("PENDING", text)
                    self.assertIn(str(path), text)
            self.assertEqual(before, (path.read_bytes(), path.stat().st_mtime_ns, list(root.iterdir())))
            self.assertFalse((root / "must-not-exist").exists())

    def test_machine_output_and_exit_codes_survive_human_and_language_options(self):
        result = {"m_verdict": "FAIL", "delivery_eligible": False, "custom": {"keep": [1, False]}}
        for language in ("zh", "en"):
            with patch("yanji.workflow.Product") as product:
                product.return_value.verify.return_value = result
                product.return_value.store.current_contract.return_value = None
                machine_code, machine = call("--lang", language, "verify", "--task", "task")
                human_code, human = call("verify", "--task", "task", "--human", "--lang", language)
            self.assertEqual(machine_code, 2)
            self.assertEqual(human_code, machine_code)
            self.assertEqual(json.loads(machine), result)
            self.assertIn("FAIL", human)
        with patch("yanji.workflow.Product") as product:
            product.return_value.verify.return_value = {"aborted": True, "delivery_eligible": False}
            self.assertEqual(call("--human", "verify", "--task", "task")[0], 130)
            product.return_value.verify.side_effect = ValueError("fixture original error")
            self.assertEqual(call("verify", "--task", "task")[0], 1)
            code, human = call("--human", "--lang", "en", "verify", "--task", "task")
            self.assertEqual(code, 1)
            self.assertIn("fixture original error", human)

    def test_help_and_parameter_errors_are_bilingual(self):
        for language, heading in (("zh", "用法"), ("en", "usage")):
            output = io.StringIO()
            with contextlib.redirect_stdout(output), self.assertRaises(SystemExit) as stopped:
                main(["explain", "--lang", language, "--help"])
            self.assertEqual(stopped.exception.code, 0)
            self.assertIn(heading, output.getvalue())
            for option in ("--human", "--details", "--lang", "--input"):
                self.assertIn(option, output.getvalue())
            error = io.StringIO()
            with contextlib.redirect_stderr(error), self.assertRaises(SystemExit) as stopped:
                main(["--lang", language, "explain"])
            self.assertEqual(stopped.exception.code, 2)
            self.assertIn("--input", error.getvalue())
            if language == "zh":
                self.assertIn("缺少 --input", error.getvalue().split("技术详情")[0])
            self.assertIn("技术详情" if language == "zh" else "Technical details", error.getvalue())

    def test_help_describes_explain_as_readable_by_default_and_verify_as_json(self):
        for language in ("zh", "en"):
            outputs = {}
            for command in ("explain", "verify"):
                output = io.StringIO()
                with contextlib.redirect_stdout(output), self.assertRaises(SystemExit) as stopped:
                    main([command, "--lang", language, "--help"])
                self.assertEqual(stopped.exception.code, 0)
                outputs[command] = " ".join(output.getvalue().split())
            readable_default = "默认使用普通语言" if language == "zh" else "readable reports are the default"
            machine_default = "省略时仍输出 JSON" if language == "zh" else "otherwise output JSON"
            self.assertIn(readable_default, outputs["explain"])
            self.assertNotIn(machine_default, outputs["explain"])
            self.assertIn(machine_default, outputs["verify"])

    def test_known_errors_preserve_original_detail_and_offer_a_specific_next_step(self):
        for detail, action in (("No attempt exists to independently verify", "verify"),
                               ("argv must be a nonempty array of strings without NUL", "argv"),
                               ("timeout_seconds must be finite, positive and at most 86400", "86400")):
            for language in ("zh", "en"):
                text = render_error({"error": "ValueError", "detail": detail}, language=language)
                self.assertIn(detail, text)
                self.assertIn(action, text.splitlines()[0])


if __name__ == "__main__":
    unittest.main()
