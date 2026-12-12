"""Bilingual, read-only views of existing records; no task evaluation or writes."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

from veritrail.canonical import sha256_json
from .report_evidence import load_attempt, RecordMismatch
from .report_summary import (check_counts, demo_attempt, headline, is_observation,
                             readings, report_identity, transfer_results)
from .sample_text import EN_TEXT


MESSAGES = {
    "goal": ("本次要做什么：{value}", "Task: {value}"),
    "scope": ("检查范围：{value}", "Scope: {value}"),
    "no_goal": ("本记录未提供任务目标。", "The task goal is not included in this record."),
    "no_scope": ("记录未说明检查范围。", "The check scope is not recorded."),
    "context_unbound": ("无法确认这份要求是否对应本次检查。下文只解释检查记录。", "The supplied task requirements could not be matched to this record. They are not used to explain its checks."),
    "assumptions": ("检查前提：{value}", "Assumptions: {value}"),
    "exclusions": ("本次检查的限制：{value}", "Outside scope: {value}"),
    "questions": ("仍需回答：{value}", "Open questions: {value}"),
    "verdict": ("检查结论：{value}（{code}）。", "Check result: {value} ({code})."),
    "no_verdict": ("本记录未提供检查结论。", "No check result is included in this record."),
    "unsupported": ("目前不能解释这种记录格式。请查看原文件，不能把本工具未识别的内容当成没有记录。", "This record format is not supported yet. Check the original file; unrecognized content must not be treated as missing."),
    "attempts": ("本文件保存 {count} 轮记录，下面逐轮说明；后一次通过不会覆盖之前的失败。", "This file contains {count} attempts, shown separately below. A later pass does not erase earlier failures."),
    "demo_overview": ("修改前：{before}；修改后：{after}；交付：{delivery}。", "Before the change: {before}; after the change: {after}; delivery: {delivery}."),
    "outcome_unrecorded": ("记录未说明", "not recorded"),
    "export_recorded": ("记录显示已导出", "recorded as exported"),
    "contract_only": ("这是一份任务要求，不是检查结果。", "These are task requirements, not a check result."),
    "execution": ("检查进度：{value}", "Check execution: {value}"),
    "status": ("任务记录：{value}", "Task status: {value}"),
    "recorded_status": ("原先保存的任务状态：{value}", "Previously recorded task status: {value}"),
    "stop_reason": ("停止原因：{value}", "Why execution stopped: {value}"),
    "eligible": ("记录显示，当时已满足交付条件。", "Delivery check conditions: recorded as met."),
    "ineligible": ("当时还不满足交付条件。", "Delivery check conditions: not met."),
    "unknown_eligibility": ("交付条件：记录没有给出明确的是或否。", "Delivery eligibility: the record does not contain an explicit true or false value."),
    "destination": ("记录显示导出位置为 {value}；未检查该目录现在的内容。", "Recorded export location: {value}. Its current contents have not been checked."),
    "receipt_only": ("有交付收据或已导出状态；未检查当前产物。", "A delivery receipt or exported status is present. The current artifact has not been checked."),
    "no_delivery": ("这份记录没有说明是否已交付。", "Delivery: the actual outcome is not recorded here."),
    "receipt_scope": ("这份收据记录了导出前的检查结果。单凭收据无法确认文件是否已导出，也无法确认文件现在的内容。", "This receipt records the checks before export. It cannot confirm that export finished or what the files contain now."),
    "diagnosis": ("这次验收的是原因排查。排查通过不等于程序已修好。", "This is a diagnosis result. A completed diagnosis does not mean the program is fixed."),
    "diagnosis_row": ("- 排查结果：{status}。{scope} [{id}]", "- Diagnosis {id} — {status}. Scope: {scope}"),
    "missing_evidence": ("缺少的检查材料：{value}", "Missing check evidence: {value}"),
    "mixed_result": ("需要核对：总结果为 PASS，但下列项目仍有未通过、出错或未能判断的记录。", "Needs review: the overall result is PASS, but some checks below failed, errored, or were not evaluated."),
    "rules": ("各项要求与实际记录：", "Requirements and recorded values:"),
    "facts": ("记录中的观察值：", "Recorded observations:"),
    "other_facts": ("另有 {count} 项观察记录，可用 --details 展开。", "Additional observations: {count}. Use --details to see them."),
    "more_rules": ("另有 {count} 项检查，可用 --details 查看。", "Other check records: {count}. Add --details to see their values."),
    "observation_rule": ("仅供观察，不单独决定验收结果", "observation only, not decisive on its own"),
    "compound": ("{kind}，共 {count} 项；详细值见 --details", "{kind} with {count} entries; use --details for values"),
    "planned_rules": ("需要检查的要求：", "Requirements to check:"),
    "rule": ("- {name} [{id}]：{status}", "- {name} [{id}]: {status}"),
    "comparison": ("。实际值｜{left}。要求{operator} {right}", "; recorded: {left}; required comparison: {operator} {right}"),
    "prediction": ("。实际值｜{left}。按这个解释，应{operator} {right}", "; recorded: {left}; prediction: {operator} {right}"),
    "not_compared": ("；实际记录 {left}；尚未比较（{reason}）", "; recorded: {left}; not compared yet ({reason})"),
    "original_comparison": ("；原规则要求 {operator} {right}", "; original rule requires: {operator} {right}"),
    "existence_check": ("；实际记录 {left}；本项检查该路径是否存在", "; recorded: {left}; this check asks whether the path exists"),
    "missing_group": ("- {where}“{fact}”{reason}，有 {count} 个检查项无法判断（NOT_EVALUATED）。", "- {where}{fact}: {reason}; {count} checks cannot yet be evaluated (NOT_EVALUATED)."),
    "group_details": ("这些缺失的记录共影响 {count} 个检查项。用 --details 查看每一项。", "Grouped by the missing reading above: {count} checks cannot yet be evaluated. Use --details to see every recorded check."),
    "planned_rule": ("- {name} [{id}]；实际检查 {left} {operator} {right}；尚无检查结果。", "- {name} [{id}]; check: {left} {operator} {right}; no result recorded yet."),
    "no_description": ("记录未提供这项要求的文字说明", "No plain-language description of this requirement is recorded"),
    "unknown": ("未记录", "not recorded"),
    "no_value": ("未取得可用值（{reason}）", "no usable value ({reason})"),
    "quantity": ("共 {expected} 项检查，已有 {evaluated} 项得出结果。这个数字也包括未通过的检查。", "Check coverage: {evaluated} evaluated / {expected} registered. Failed checks also count as evaluated."),
    "unresolved": ("尚未判断的要求：{value}", "Requirements still unresolved: {value}"),
    "unresolved_count": ("尚未判断的检查项：{count}，具体情况见上文；完整编号见 --details。", "Unresolved checks: {count}, described above. Use --details for all IDs."),
    "limitation": ("限制：{value}", "Limitation: {value}"),
    "broken": ("修改前的记录：", "Before the change:"),
    "repaired": ("修改后的记录：", "After the change:"),
    "delivery": ("交付记录：", "Delivery record:"),
    "receipt": ("收据中的记录：", "Receipt contents:"),
    "case": ("分别记录的情况：{value}", "Recorded case: {value}"),
    "feedback": ("最近检查的反馈：", "Latest check feedback:"),
    "root": ("文件位置：{value}", "Files: {value}"),
    "workspace": ("工作目录：{value}", "Workspace: {value}"),
    "path": ("文件位置：{value}", "File: {value}"),
    "proposal_id": ("修改建议编号：{value}", "Revision proposal: {value}"),
    "revision": ("记录中的要求版本：{value}", "Recorded requirements revision: {value}"),
    "record_time": ("记录时间（{field} 原值）：{value}", "Recorded timestamp ({field}, as stored): {value}"),
    "identity": ("任务和版本：{value}", "Record identity: {value}"),
    "original_goal": ("最初目标：{value}", "Original goal: {value}"),
    "changed_requirements": ("注意：原任务要求已经改动；后来的通过不能代替对最初要求的完成说明。", "Important: the original requirements changed. A later pass does not show that the original requirements were fulfilled."),
    "current_scope": ("结果只适用于记录中这一版任务要求。", "The result applies only to the requirements version in this record."),
    "completion_scope": ("记录中的完成范围：{value}", "Recorded completion scope: {value}"),
    "authorized_changes": ("记录中获授权的改动：", "Changes recorded as authorized:"),
    "proposed_changes": ("提案中列出的改动（不表示已经批准或执行）：", "Proposed changes (not proof of approval or execution):"),
    "authorization_record": ("这是一份授权决定记录，不是修改或交付完成记录。", "This records authorization decisions, not completed changes or delivery."),
    "decisions": ("逐项授权决定：", "Recorded authorization decisions:"),
    "decision": ("- {id}：{action}；理由：{reason}", "- {id}: {action}; reason: {reason}"),
    "change": ("- {action} {path}：{before} → {after}", "- {action} {path}: {before} → {after}"),
    "contract_path": ("任务要求文件：{value}", "Task requirements file: {value}"),
    "source": ("详细记录：{value}", "Full record: {value}"),
    "time": ("本说明只读记录，没有重新运行实验。", "This view only reads records. It did not rerun the experiment."),
    "no_measurements": ("单份结果没有记录实际扣款金额。请用 --attempt 查看整轮记录。", "This result alone does not show how much was debited. Use --attempt to read the full set of records."),
    "record_mismatch": ("这轮记录有缺失或对不上，无法把它们合在一起解释。请核对下方文件。", "These records are missing or disagree. Check the files below before using them together."),
    "raw_paths": ("原始文件可在本轮目录中查看。验收结果见 acceptance/acceptance-report.json，检查记录见 observations.json，程序见 candidate/。", "In the attempt folder, open acceptance/acceptance-report.json for the verdict, observations.json for the checks and candidate/ for the program."),
    "detail_hint": ("用 --details 查看逐项要求、数值和原始文件位置。", "Use --details for individual requirements, values and source files."),
    "original_reason": ("- 原始原因：{value}", "- Recorded reason: {value}"),
    "changed_proof": ("保存的结果与本次核对不同：{value}", "The saved result differs from the check: {value}"),
    "invalid_record": ("无法读取或核对必要记录。请检查文件是否存在、可读且未被修改。", "A required record could not be read or checked. Check its location, access permissions, and whether it changed."),
    "error_abort": ("操作已中断。请先查看已有记录，再决定是否继续。", "The operation was interrupted. Check the saved records before deciding whether to continue."),
    "error_file": ("未能读取或写入指定位置。请核对路径、文件是否存在以及访问权限。", "Couldn't read or write the requested location. Check the path, whether the file exists, and access permissions."),
    "error_json": ("文件未能按 UTF-8 JSON 读取。请检查文件格式和编码。", "Couldn't read this file as UTF-8 JSON. Check its format and encoding."),
    "error_other": ("操作未完成。请核对输入并查看技术详情；用法见 yanji --help。", "The operation did not complete. Check the inputs and technical details. Run yanji --help for usage."),
    "technical": ("技术详情：{value}", "Technical details: {value}"),
}
VERDICTS = {
    "PASS": ("通过，仅限本次已列出的要求", "passed within the stated requirements"),
    "FAIL": ("未通过，至少有一项要求没达到", "failed: at least one requirement was not met"),
    "PENDING": ("证据不够，暂时不能确认是否通过", "We don't have enough evidence yet"),
    "INCONCLUSIVE": ("无法判断，记录或检查规则有问题", "cannot decide: there is a problem with the records or checks"),
    "UNAVAILABLE": ("暂无可用结论", "no result is available"),
}
STATES = {
    "PASS": ("通过", "passed"), "FAIL": ("未通过", "failed"),
    "NOT_EVALUATED": ("未能判断", "not evaluated"), "ERROR": ("检查出错", "check error"),
    "PENDING": ("暂时不能确认是否通过", "not enough evidence to confirm a pass"),
    "INCONCLUSIVE": ("无法判断", "inconclusive"), "UNAVAILABLE": ("没有可用结果", "unavailable"),
    "INTERRUPTED": ("已中断", "interrupted"),
    "COMPLETED": ("已执行完毕", "completed"), "PLANNED": ("尚未执行", "not run"),
    "ABORTED": ("已中断", "interrupted"), "SUPPORTED": ("现有材料支持这个解释", "supported by the recorded evidence"),
    "REFUTED": ("现有记录与这个解释不符", "refuted by the recorded evidence"),
    "UNKNOWN": ("材料不足，尚不能判断", "unknown: insufficient evidence"),
    "AMBIGUOUS": ("仍有多个解释，尚不能区分", "multiple explanations remain"),
    "QUALIFIED": ("实验满足已登记的条件", "experiment conditions met"),
    "UNQUALIFIED": ("实验未满足已登记的条件", "experiment conditions not met"),
    "READY": ("等待开始", "ready"), "RUNNING": ("正在执行", "running"),
    "PASSED": ("本次检查通过", "checks passed"), "DELIVERED": ("记录显示已导出", "recorded as exported"),
    "STALE": ("旧结果已不能用于当前工作目录", "previous result is stale for the current workspace"),
    "NEEDS_REPAIR": ("需要修正后重新检查", "changes and another check are needed"),
    "NEEDS_INPUT": ("等待回答问题", "waiting for answers"), "BLOCKED": ("当前无法继续", "cannot continue"),
    "VERIFIED": ("检查通过，是否交付还要另查", "checks passed. Check delivery separately"),
    "BUDGET_EXHAUSTED": ("本次尝试次数已用完", "attempt limit reached"),
    "CONTRACT_CHANGED": ("任务要求已变化", "task requirements changed"),
}
OPERATORS = {"eq": ("等于", "equals"), "ne": ("不等于", "does not equal"),
             "lt": ("小于", "less than"), "le": ("不大于", "at most"),
             "gt": ("大于", "greater than"), "ge": ("不小于", "at least"),
             "contains": ("包含", "contains"), "in": ("属于", "is in"),
             "subset": ("是其子集", "is a subset of"), "set_eq": ("包含相同元素", "has the same elements as"),
             "length_eq": ("长度等于", "has length")}
FACT_NAMES = {
    "normal_payment_consistent": ("正常转账后的金额与记录一致", "normal transfer balances match the records"),
    "concurrent_idempotent": ("并发重复请求只处理一次", "concurrent duplicate requests are processed once"),
    "lost_ack_retry_idempotent": ("响应丢失后重试不重复入账", "retrying a lost response does not duplicate the transfer"),
    "rollback_atomic": ("失败时整笔操作回滚", "the whole operation rolls back on failure"),
    "concurrency_overlapped": ("两个进程都已就绪且仍在运行", "both processes were ready and still running"),
    "rollback_fault_observed": ("确实触发了用于检查回滚的故障", "the rollback test fault actually occurred"),
    "candidate_compiles": ("待检查程序能够编译", "the candidate compiles"),
    "semantics_preserved": ("修改前后的程序结果一致", "original and modified programs produce the same results"),
    "boundary_cases_preserved": ("边界输入的结果保持一致", "boundary inputs produce the same results"),
    "baseline_matches_oracle": ("未修改程序的结果符合独立计算结果", "the baseline matches the independent expected results"),
    "preserves_multiset": ("每个输入元素及其出现次数都被保留", "every input occurrence is preserved"),
    "ordered": ("结果按从小到大排列", "the result is in ascending order"),
    "well_formed": ("输入符合规定格式", "the input has the required format"),
    "run_count": ("实际观察到的执行次数", "number of observed runs"),
    "ledger_matches_rows": ("金额与实际记录一致", "the balance matches the recorded rows"),
    "same_request_rows": ("同一请求对应的入账条数", "number of credit entries for the same request"),
    "currency": ("币种", "currency"), "amount": ("金额", "amount"),
    "initial_balance": ("初始余额", "initial balance"), "replays": ("请求送达总次数", "total request deliveries"),
    "balance": ("账户余额", "account balance"),
    "python": ("Python 版本", "Python version"), "sqlite": ("SQLite 版本", "SQLite version"),
    "candidate_file_sha256": ("程序文件的 SHA-256 校验值", "candidate file SHA-256"),
    "candidate_sha256": ("程序版本", "candidate version"), "attempt_id": ("检查轮次", "check attempt"),
    "tools_sha256": ("检查工具版本", "check tool version"), "exit_code": ("程序退出状态", "program exit code"),
}
REASONS = {
    "ACCEPTANCE_ASSERTION_FAILED": ("至少一项必查要求未满足。", "At least one required check failed."),
    "ACCEPTANCE_PASS": ("必需材料齐全，决定本次验收结果的检查已通过。", "Required evidence is available, and the checks needed to accept this result passed."),
    "ACCEPTANCE_EVIDENCE_PENDING": ("证据不够，暂时不能确认是否通过。", "We don't have enough evidence yet."),
    "ACCEPTANCE_INTEGRITY_BLOCKED": ("材料对应关系或检查规则有问题，不能可靠下结论。", "The records do not match, or a check rule could not be evaluated reliably."),
    "CANDIDATE_CHANGED": ("工作目录已变化，旧结果不再适用。", "The workspace changed; the previous result no longer applies."),
    "CONTRACT_CHANGED": ("任务要求已变化，需要按新要求检查。", "Task requirements changed; checks must use the new requirements."),
    "TOOLS_CHANGED": ("检查工具已变化。", "Check tools changed."),
    "UNRESOLVED_QUESTIONS": ("仍有问题需要回答。", "Questions still need answers."),
    "NO_CURRENT_ATTEMPT": ("还没有本次任务的检查记录。", "No current check attempt is recorded."),
    "RETAINED_EVIDENCE_CHANGED_OR_MISSING": ("保存的材料有变化或缺失。", "Saved evidence changed or is missing."),
    "RECEIPT_RESULT_CHANGED": ("保存的收据与本次核对结果不同。", "The saved receipt differs from the check result."),
    "EXECUTION_INCOMPLETE": ("检查没有完整执行。", "Checks did not finish."),
}
TEXT = {
    "Establish a bounded explanation of repeated credit under duplicate delivery": "在已登记的实验范围内，查明重复请求为何导致重复入账",
    "Two repetitions, one SQLite candidate, amount 7; compare the two registered hypotheses only": "同一个 SQLite 程序、金额 7、两次重复实验；只比较已登记的两个解释",
    "Repairing this intentionally broken candidate": "修复这个有意保留缺陷的程序",
    "All possible causes": "所有可能的原因", "Other schedules and workloads": "其他执行顺序和工作负载",
    "Only preregistered variables, trials and hypotheses are examined; unmodelled causes remain outside scope.": "这里只检查事先登记的条件、实验和解释；其他可能原因不在检查范围内。",
    "Trusted adapters supply actual measurements; this protocol does not establish their domain adequacy.": "数据来自指定的检查工具。仅凭这次结果，无法判断工具能否发现所有相关问题。",
    "v1 controls are descriptive metadata; no controlled-experiment or causal-diagnosis qualification is granted.": "本记录中的实验条件只是文字说明，不能据此认定已经完成对照实验或原因排查。",
}
PLAIN_ENGLISH = {
    "Only preregistered variables, trials and hypotheses are examined; unmodelled causes remain outside scope.": "Only the registered conditions, runs, and explanations were checked. Other causes remain outside this scope.",
    "Trusted adapters supply actual measurements; this protocol does not establish their domain adequacy.": "Measurements come from the selected check tools. This record does not show whether those tools cover all relevant problems.",
    "v1 controls are descriptive metadata; no controlled-experiment or causal-diagnosis qualification is granted.": "The recorded controls are descriptions only. They do not show that a controlled experiment or diagnosis was completed.",
}


def choose(pair, language="zh"):
    if language not in {"zh", "en"}:
        raise ValueError("language must be 'zh' or 'en'")
    return pair[language == "en"]


def requested_language(argv):
    language = "zh"
    for index, token in enumerate(argv):
        candidate = argv[index + 1] if token == "--lang" and index + 1 < len(argv) else token[7:] if token.startswith("--lang=") else None
        if candidate in {"zh", "en"}:
            language = candidate
    return language


class HumanArgumentParser(argparse.ArgumentParser):
    """Translate usage guidance, while retaining argparse's diagnostic details."""
    def __init__(self, *args, language="zh", **kwargs):
        self.language = language
        kwargs["add_help"] = False
        super().__init__(*args, **kwargs)
        self._positionals.title = choose(("命令", "commands"), language)
        self._optionals.title = choose(("选项", "options"), language)
        self.add_argument("-h", "--help", action="help", help=choose(("显示用法并退出", "show usage and exit"), language))

    def format_usage(self):
        value = super().format_usage()
        return value.replace("usage: ", "用法：", 1) if self.language == "zh" else value

    def format_help(self):
        value = super().format_help()
        return value.replace("usage: ", "用法：", 1) if self.language == "zh" else value

    def error(self, message):
        guidance = choose(("参数有误。请按用法补充或修改参数；使用 --help 查看说明。", "Invalid arguments. Check the command usage or use --help."), self.language)
        if self.language == "zh":
            if message.startswith("the following arguments are required: "):
                missing = message.partition(": ")[2]
                guidance = ("缺少 --input。请用 --input 指定要查看的文件。" if missing == "--input"
                            else f"请补上必填参数 {missing}。用 --help 查看用法。")
            elif message.startswith("unrecognized arguments: "):
                guidance = f"无法识别这些参数 {message.partition(': ')[2]}。用 --help 查看用法。"
        if "--input" in message and "--attempt" in message:
            if "required" in message:
                guidance = choose(("缺少 --input 或 --attempt。请指定结果文件或整轮记录目录。",
                                   "Choose --input for one file or --attempt for the full attempt folder."), self.language)
            else:
                guidance = choose(("请只选一种查看方式。用 --input 读文件，或用 --attempt 读整轮目录。",
                                   "Use either --input or --attempt, not both."), self.language)
        self.exit(2, self.format_usage() + guidance + "\n" + choose(MESSAGES["technical"], self.language).format(value=message) + "\n")


def add_display_arguments(parser, *, subcommand=False, language="zh", readable_default=False):
    human_help = (("默认使用普通语言显示结果；此选项可省略", "readable reports are the default; this option is optional") if readable_default else
                  ("用普通语言显示结果；省略时仍输出 JSON", "show a readable report; otherwise output JSON"))
    parser.add_argument("--human", action="store_true", default=argparse.SUPPRESS if subcommand else False,
                        help=choose(human_help, language))
    parser.add_argument("--lang", choices=("zh", "en"), default=argparse.SUPPRESS if subcommand else language,
                        help=choose(("选择帮助、错误提示和报告的语言（默认中文，en 表示英文）", "language for help, errors and readable reports (default: zh)"), language))
    parser.add_argument("--details", action="store_true", default=argparse.SUPPRESS if subcommand else False,
                        help=choose(("在报告中列出每项检查及其实际结果", "include all check items and values in readable reports"), language))


def _objects(value):
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _is_contract(value):
    return isinstance(value, dict) and isinstance(value.get("obligations"), list) and "goal" in value


def _contract_digest(value):
    request = value.get("request") if isinstance(value.get("request"), dict) else {}
    expected = value.get("contract_sha256", request.get("contract_sha256"))
    if isinstance(expected, str):
        return expected
    if isinstance(value.get("receipt"), dict):
        expected = _contract_digest(value["receipt"])
        if expected is not None:
            return expected
    plan = value.get("plan") if isinstance(value.get("plan"), dict) else {}
    for spec in _objects(plan.get("observation_specs")):
        coordinates = spec.get("coordinates")
        if isinstance(coordinates, dict) and isinstance(coordinates.get("contract_sha256"), str):
            return coordinates["contract_sha256"]
    return None


def _missing_reading_key(row):
    rule = row.get("rule_result", row)
    if not isinstance(rule, dict) or row.get("status", rule.get("status")) != "NOT_EVALUATED":
        return None
    missing = []
    for side in ("left", "right"):
        operand = rule.get(side)
        if isinstance(operand, dict) and operand.get("resolved") is False and operand.get("path") and operand.get("resolution") in {"MISSING_PATH", "MISSING_REQUIREMENT"}:
            missing.append((side, operand.get("requirement_id"), operand["path"], operand["resolution"], operand.get("evidence_sha256")))
    # Do not combine different sources, paths, reasons, or statuses. Only one
    # missing reading per row is summarized; other shapes keep their full row.
    if len(missing) == 1:
        return ("NOT_EVALUATED", tuple(missing), rule.get("explanation"))
    return None


class _View:
    def __init__(self, language, details=False):
        choose(("", ""), language)
        self.language = language
        self.details = details
        self.lines = []
        self.hypotheses = {}

    def t(self, key, **values):
        return choose(MESSAGES[key], self.language).format(**values)

    def add(self, key, **values):
        self.lines.append(self.t(key, **values))

    def join_items(self, items):
        return ("\n  • " if self.language == "zh" else "; ").join(items)

    def value(self, value):
        if type(value) is bool:
            return choose(("是（true）", "true"), self.language) if value else choose(("否（false）", "false"), self.language)
        if value is None:
            return choose(("空值（null）", "null"), self.language)
        if not self.details and isinstance(value, (dict, list)):
            return self.t("compound", kind=choose(("对象", "object"), self.language) if isinstance(value, dict) else choose(("列表", "list"), self.language), count=len(value))
        return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)

    def text(self, value):
        if not isinstance(value, str):
            return self.value(value)
        if value.startswith(("Require ", "Observe ")):
            name = value.split(" ", 1)[1]
            return choose(FACT_NAMES[name], self.language) if name in FACT_NAMES else value
        if self.language == "zh":
            return TEXT.get(value, value)
        if value in EN_TEXT:
            return EN_TEXT[value]
        if value in PLAIN_ENGLISH:
            return PLAIN_ENGLISH[value]
        return next((original for original, translated in TEXT.items() if translated == value), value)

    def state(self, value):
        return choose(STATES.get(value, ("未识别的状态", "unrecognized state")), self.language) + f" ({value})"

    def operand(self, operand):
        if not isinstance(operand, dict):
            return self.value(operand)
        if operand.get("kind") == "LITERAL":
            return self.value(operand["value"]) if "value" in operand else self.t("unknown")
        path = operand.get("path")
        label = choose(FACT_NAMES[str(path).rsplit("/", 1)[-1]], self.language) if str(path).rsplit("/", 1)[-1] in FACT_NAMES else str(path or self.t("unknown"))
        if self.details and path and label != path:
            label += f" [{path}]"
        separator = "：" if self.language == "zh" else ": "
        if "resolved" in operand and operand["resolved"] is not True:
            return label + separator + self.t("no_value", reason=operand.get("resolution", self.t("unknown")))
        return label + separator + self.value(operand["value"]) if "value" in operand else label

    def method_location(self, method):
        experiment, trial = method.get("experiment", self.t("unknown")), method.get("trial", self.t("unknown"))
        arm_id = str(method.get("arm", self.t("unknown")))
        if self.language == "zh":
            arm = {"baseline": "对照组", "intervention": "实验组"}.get(arm_id, arm_id)
            name = "重复请求实验" if experiment == "replay" else f"实验 {experiment}"
            round_name = {"first": "第一轮", "second": "第二轮"}.get(str(trial), f"轮次 {trial} ")
            raw = f" [{experiment}/{trial}/{arm_id}]" if self.details else ""
            return f"{name}，{round_name}{arm}{raw}："
        arm = {"baseline": "control", "intervention": "changed-condition group"}.get(arm_id, arm_id)
        return f"Experiment {experiment}, trial {trial}, {arm}: "

    def missing_group(self, rows, key):
        operand = key[1][0]
        path, resolution = operand[2], operand[3]
        fact = str(path).rsplit("/", 1)[-1]
        label = choose(FACT_NAMES[fact], self.language) if fact in FACT_NAMES else str(path)
        locations = list(dict.fromkeys(self.method_location(row["method"]) for row in rows
                                      if isinstance(row.get("method"), dict)))
        # Without recorded experiment coordinates, keep the exact path visible.
        where = " / ".join(locations)
        if not where and label != path:
            label += f" [{path}]"
        reason = choose(("没有记录", "this reading is missing"), self.language) if resolution == "MISSING_PATH" else choose(("缺少对应的检查材料", "no usable evidence is linked to this reading"), self.language) if resolution == "MISSING_REQUIREMENT" else self.t("no_value", reason=resolution)
        if key[2] and key[2] not in {"The left Evidence path is not present.", "The right Evidence path is not present.", "The required Evidence is not uniquely bound.", "The right requirement is not uniquely bound."}:
            reason += "; " + str(key[2])
        self.add("missing_group", where=where, fact=label, reason=reason + f" ({resolution})", count=len(rows))

    def rule(self, row, descriptions, planned_rules):
        rule = row.get("rule_result", row)
        rule = rule if isinstance(rule, dict) else {}
        identifier = row.get("id", self.t("unknown"))
        description = row.get("statement") or descriptions.get(identifier)
        left = rule.get("left") if isinstance(rule.get("left"), dict) else {}
        fact = str(left.get("path")).rsplit("/", 1)[-1]
        name = self.text(description) if description else choose(FACT_NAMES[fact], self.language) if fact in FACT_NAMES else self.t("no_description")
        method = row.get("method") if isinstance(row.get("method"), dict) else {}
        role = method.get("role")
        if role and isinstance(row.get("statement"), str) and row["statement"].startswith(role + ": "):
            field = choose(FACT_NAMES[fact], self.language) if fact in FACT_NAMES else str(left.get("path", self.t("unknown")))
            name = self.method_location(method) + field
            if "hypothesis" in method:
                hypothesis = method["hypothesis"]
                label = choose(("解释", "explanation"), self.language)
                if self.language == "zh":
                    statement = self.hypotheses.get((method.get("diagnosis"), hypothesis))
                    label = {"这个程序每收到一次相同请求，就会再入账一次。": "每次都入账",
                             "这个程序对同一请求只入账一次。": "只入账一次"}.get(statement, label)
                name += f" ({label} {hypothesis})"
        shown_id = identifier[:15] + "…" if not self.details and isinstance(identifier, str) and identifier.startswith("method-") else identifier
        line = self.t("rule", name=name, id=shown_id, status=self.state(row.get("status", rule.get("status", "UNKNOWN"))))
        if rule.get("severity") == "OBSERVATION":
            line += ("。" if self.language == "zh" else "; ") + self.t("observation_rule")
        if self.details and "severity" in rule:
            line += f" [severity={rule['severity']}]"
        if "left" in rule or "right" in rule:
            operator = rule.get("operator", self.t("unknown"))
            right = rule.get("right")
            if isinstance(right, dict) and right.get("resolution") == "NOT_APPLICABLE":
                line += self.t("existence_check" if operator == "exists" else "not_compared", left=self.operand(rule.get("left")), reason="NOT_APPLICABLE")
                original = planned_rules.get(rule.get("id"), {})
                original_right = original.get("right")
                if self.details and operator != "exists" and original.get("operator") == operator and original.get("left") == {"requirement_id": left.get("requirement_id"), "path": left.get("path")} and "right" in original and not (isinstance(original_right, dict) and set(original_right) == {"requirement_id", "path"}):
                    line += self.t("original_comparison", operator=choose(OPERATORS[operator], self.language) if operator in OPERATORS else str(operator), right=self.value(original_right))
            else:
                comparison = "prediction" if rule.get("severity") == "OBSERVATION" and "hypothesis" in method else "comparison"
                left_text, right_text = self.operand(rule.get("left")), self.operand(right)
                if self.language == "zh" and operator == "eq":
                    expectation = "该解释的预测" if comparison == "prediction" else "要求"
                    line += f"。实际记录｜{left_text}。{expectation}｜{right_text}"
                else:
                    line += self.t(comparison, left=left_text, right=right_text,
                                   operator=choose(OPERATORS[operator], self.language) if operator in OPERATORS else str(operator))
        self.lines.append(line)


def render_error(value, *, language="zh"):
    view = _View(language)
    error = value.get("error", view.t("unknown"))
    key = "error_abort" if error == "ABORTED" else "error_file" if error in {"FileNotFoundError", "PermissionError", "IsADirectoryError"} else "error_json" if error in {"JSONDecodeError", "UnicodeDecodeError"} else "error_other"
    detail = str(value.get("detail", ""))
    known = [
        (("Unexpected message event", "Unexpected value", "Wrong type in", "Invalid message", "Missing or unexpected fields"),
         ("消息类型或内容不符合约定。请核对字段和格式版本。", "The message type or contents do not match the agreed format. Check its fields and version.")),
        (("Reply does not match", "This message is not a reply"),
         ("这份回复和你提供的请求对不上。请检查任务、版本和轮次。", "The reply does not match the supplied request. Check the task, version and run.")),
        (("Message digest mismatch",), ("消息和保存的摘要对不上。请核对原件。", "The message differs from its saved digest. Check the original.")),
        (("Task ID must be",), ("任务编号须为 1 到 64 个字符，只能用英文字母、数字、下划线或连字符。", "Use 1 to 64 characters for the task ID. Only English letters, digits, underscores and hyphens are allowed.")),
        (("Could not safely read this JSON record",), ("无法读取这份 JSON。请检查文件路径、格式、重复字段和权限。", "Cannot read this JSON. Check the path, format, duplicate keys and file permissions.")),
        (("Task records not found",), ("找不到任务记录。请核对任务编号和保存目录。", "No task records found. Check the task ID and store.")),
        (("Path does not exist: ",), ("找不到指定的文件或目录。请检查路径是否正确。", "The file or directory was not found. Check the path.")),
        (("No attempt exists to independently verify",), ("还没有检查记录。请先运行 verify，再决定是否交付。", "No check attempt is recorded. Run verify before requesting delivery.")),
        (("Export destination already exists", "Export destination appeared", "Snapshot destination already exists"), ("输出目录已经存在。请指定新目录；不会覆盖已有文件。", "The output directory already exists. Choose a new directory; existing files will not be overwritten.")),
        (("Unresolved questions", "Resolve pending questions"), ("仍有问题未解决。请先查看问题并回答；任务要求中的问题需要经授权修改要求。", "Open questions remain. Review and answer them; questions in the requirements need an authorized revision.")),
        (("Snapshot bytes, directory shape, or file modes changed", "Current workspace differs", "Candidate changed", "Candidate file changed"), ("待检查文件或保存的副本已经变化。请保留旧记录，检查变化后重新运行 verify。", "The candidate or saved snapshot changed. Keep the old records, review the changes, and run verify again.")),
        (("Legacy task has no frozen operator authority",), ("这个任务没有登记修改要求的操作者。请保留原任务记录，由操作者决定下一步。", "No revision operator was enrolled for this task. Keep its records and ask the operator how to proceed.")),
        (("Direct revision is forbidden", "A signed, explicit operator authorization is required"), ("当前没有可用于这次修改的授权。请按修改建议流程由操作者明确授权。", "This revision has no applicable authorization. Use the proposal workflow and obtain explicit operator authorization.")),
        (("Operator authorization signature is invalid", "Operator key does not match"), ("授权文件或密钥未通过核对。请使用任务登记的操作者密钥检查对应授权文件。", "The authorization or key did not match. Check the authorization file using the operator key enrolled for this task.")),
        (("Revision authorization has already been consumed",), ("这份授权已经使用过。请先查看修改是否已完成，不要重复提交。", "This authorization was already used. Check whether the revision completed before submitting another request.")),
        (("Operator authorization expired", "Proposal expired"), ("修改建议或授权尚未生效或已经过期。请核对有效期，必要时重新申请。", "The proposal or authorization is not yet valid or has expired. Check its validity period and obtain a new one if needed.")),
        (("argv must be",), ("助手命令配置不正确。argv 必须是非空的字符串列表。", "The agent command is invalid. argv must be a nonempty list of strings.")),
        (("timeout_seconds must be",), ("超时设置不正确。timeout_seconds 须是大于 0 且不超过 86400 的有限数字。", "The timeout is invalid. timeout_seconds must be a finite number greater than 0 and no more than 86400.")),
        (("command executable is unavailable",), ("找不到要运行的程序。请核对命令路径和程序安装情况。", "The command executable is unavailable. Check its path and installation.")),
    ]
    explanation = next((pair for prefixes, pair in known if any(detail.startswith(prefix) for prefix in prefixes)), None)
    if error == "RecordMismatch":
        view.add("record_mismatch")
    elif explanation:
        view.lines.append(choose(explanation, language))
    elif error == "FileNotFoundError":
        view.lines.append(choose(("找不到指定的文件或目录。请检查路径是否正确。", "The file or directory was not found. Check the path."), language))
    else:
        view.add(key)
    view.add("technical", value=str(error) + (": " + str(value["detail"]) if "detail" in value else ""))
    return "\n".join(view.lines)


def render_report(value, *, source=None, contract=None, language="zh", details=False,
                  bound=None, operation="read", demo_root=None, _nested=False):
    """Describe supplied records only. Both languages use the same fact selection."""
    view = _View(language, details)
    if not isinstance(value, dict):
        raise ValueError(choose(("记录必须是 JSON 对象。", "The record must be a JSON object."), language))
    if value.get("schema_version") == "yanji-reconciliation/1":
        from .reconciliation_text import render_reconciliation
        try:
            view.lines.append(render_reconciliation(value, language, details, saved=True))
        except (KeyError, TypeError, AttributeError) as exc:
            raise ValueError(choose(("对账报告缺少字段或格式有误。请核对原文件。",
                                     "The reconciliation report is incomplete or malformed. Check the original file."), language)) from exc
        if source is not None:
            view.add("source", value=source)
        return "\n".join(view.lines)
    delivery_trace = all(key in value for key in ("delivery_id", "task_id", "destination"))
    if "error" in value and not delivery_trace:
        view.lines.append(render_error(value, language=language))
        if source is not None:
            view.add("source", value=source)
        return "\n".join(view.lines)
    attempts = _objects(value.get("attempts"))
    known = _is_contract(value) or attempts or delivery_trace or any(key in value for key in (
        "m_verdict", "verdict", "status", "results", "broken", "repaired", "delivery", "receipt", "feedback",
        "root", "workspace", "path", "proposal_id", "execution_status", "delivery_eligible", "scope", "goal"))
    if not known:
        view.add("unsupported")
        if source is not None:
            view.add("source", value=source)
        return "\n".join(view.lines)
    if bound is not None:
        bound.check_result(value)
        contract = bound.contract
        if source is None:
            source = bound.root
    context = value if _is_contract(value) else value.get("contract")
    context = context if _is_contract(context) else None
    if context is None and _is_contract(contract):
        expected = _contract_digest(value)
        if expected is not None and sha256_json(contract) == expected:
            context = contract
        else:
            view.add("context_unbound")
    verdict = value.get("m_verdict", value.get("verdict"))
    method_summary = value.get("kind") == "real-sqlite-controlled-diagnosis-and-counterexamples"
    method = value.get("method") if isinstance(value.get("method"), dict) else {}
    diagnoses = _objects(method.get("diagnoses"))
    diagnosis_task = bool(diagnoses or method_summary or (context or {}).get("diagnoses") or
                          value.get("task_kind") == "bounded-diagnosis-of-intentionally-broken-program")
    zh = language == "zh"
    rows = _objects(value.get("ledger")) or _objects(value.get("rule_results"))
    coverage = bound.result["coverage"] if bound else value.get("coverage")
    highlights = transfer_results(bound, rows, zh) if bound else {}
    if delivery_trace and "published" in value:
        if value["published"] is True:
            view.lines.append("交付记录显示文件已导出。" if zh else "Delivery recorded an export.")
        else:
            view.lines.append("交付记录未确认文件已导出。" if zh else "Delivery did not confirm an export.")
        if "error" in value:
            view.lines.append(render_error(value, language=language))
    elif delivery_trace and "m_verdict" in value:
        received = view.state(verdict) if isinstance(verdict, str) else view.t("unknown")
        view.lines.append(f"交付系统收到的结果是{received}。请另查验迹发出的结果。" if zh else
                          f"The delivery system received this result: {received}. Check Yanji's original result separately.")
    elif delivery_trace:
        view.lines.append("有人请求导出文件。是否导出还要另查。" if zh else
                          "An export was requested. Check the outcome to see whether it finished.")
    elif verdict is not None:
        title = headline(verdict, diagnosis_task, zh)
        if title:
            view.lines.append(title)
        else:
            view.add("verdict", code=verdict, value=choose(VERDICTS.get(verdict, ("记录中的未知结论", "unrecognized recorded result")), language))
        if diagnosis_task:
            supported = [h["statement"] for d in diagnoses if d.get("status") == "SUPPORTED"
                         for h in _objects(d.get("hypotheses")) if h.get("status") == "SUPPORTED" and h.get("statement")]
            if bound and verdict == "PASS" and supported:
                for finding in supported:
                    view.lines.append(view.text(finding))
                view.lines.append("排查通过不等于程序已修好。" if zh else
                                  "A completed diagnosis does not mean the program is fixed.")
            else:
                view.add("diagnosis")
        if verdict == "PASS" and any(not is_observation(row) and row.get("status") != "PASS" for row in rows):
            view.add("mixed_result")
        view.lines.extend(f"{i}. {line}" for i, line in enumerate(highlights.values(), 1))
        view.lines.extend(check_counts(rows, coverage, zh))
        if bound and (bound.transfers or bound.trials):
            view.lines.extend(readings(bound, zh, details))
        elif not bound and any(row.get("id") in {"concurrent-idempotent", "rollback-atomic"} for row in rows):
            view.add("no_measurements")
    elif method_summary:
        view.add("diagnosis")
    elif any(key in value for key in ("broken", "repaired")):
        def recorded_result(record):
            if isinstance(record, dict):
                code = record.get("m_verdict", record.get("verdict"))
                if code is not None:
                    return view.state(code)
            return view.t("outcome_unrecorded")
        export = value.get("delivery")
        exported = isinstance(export, dict) and (export.get("status") == "DELIVERED" or
            (bool(export.get("destination")) and (isinstance(export.get("receipt"), dict) or isinstance(export.get("receipt_sha256"), str))))
        view.add("demo_overview", before=recorded_result(value.get("broken")), after=recorded_result(value.get("repaired")),
                 delivery=view.t("export_recorded") if exported else view.t("outcome_unrecorded"))
    elif _is_contract(value):
        view.add("contract_only")
    elif isinstance(value.get("decisions"), list) and "proposal_id" in value:
        view.add("authorization_record")
    elif attempts:
        view.add("attempts", count=len(attempts))
    elif not any(key in value for key in ("results", "broken", "repaired", "delivery", "receipt", "feedback")):
        view.add("no_verdict")
    goal = context.get("goal") if context else value.get("goal")
    scope = context.get("scope") if context else value.get("scope")
    if goal:
        view.add("goal", value=view.text(goal))
    elif not _nested and demo_root is None:
        view.add("no_goal")
    if scope:
        view.add("scope", value=view.text(scope))
    elif not _nested and demo_root is None:
        view.add("no_scope")
    for field in ("date", "created_at", "generated_at", "captured_at", "issued_at", "expires_at"):
        if field == "created_at" and rows and value.get("report_kind"):
            continue
        if isinstance(value.get(field), (str, int, float)) and type(value[field]) is not bool:
            displayed_time = value[field]
            if "proposal_id" in value and type(displayed_time) is int and field in {"created_at", "issued_at", "expires_at"}:
                try:
                    displayed_time = f"{displayed_time} / {datetime.fromtimestamp(displayed_time, timezone.utc).isoformat()}"
                except (ValueError, OverflowError, OSError):
                    pass
            view.add("record_time", field=field, value=displayed_time)
    request = bound.request if bound else value.get("request") if isinstance(value.get("request"), dict) else {}
    if "created_at" in request and not rows:
        view.add("record_time", field="request.created_at", value=request["created_at"])
    candidate = value.get("candidate") if isinstance(value.get("candidate"), dict) else {}
    identifiers = {key: value.get(key, request.get(key)) for key in ("task_id", "attempt_id", "run_id", "acceptance_id", "delivery_id")}
    identifiers["candidate_sha256"] = value.get("candidate_sha256", request.get("candidate_sha256", candidate.get("sha256")))
    if details:
        for field in ("contract_sha256", "tools_sha256"):
            identifiers[field] = value.get(field, request.get(field))
    identity = []
    for field, identifier in identifiers.items():
        if isinstance(identifier, str):
            shown = identifier[:12] + "…" if not details and field.endswith("sha256") and len(identifier) > 12 else identifier
            identity.append(f"{field}={shown}")
    if identity and (details or not rows):
        view.add("identity", value="; ".join(identity))
    if value.get("original_commitments_changed") is True:
        view.add("changed_requirements")
    if isinstance(value.get("original_goal"), str):
        view.add("original_goal", value=view.text(value["original_goal"]))
    if value.get("completion_scope") == "current_frozen_contract_only":
        view.add("current_scope")
    elif "completion_scope" in value:
        view.add("completion_scope", value=view.text(value["completion_scope"]))
    authorized = [change for revision in _objects(value.get("authorized_changes")) for change in _objects(revision.get("changes"))]
    proposed = _objects(value.get("changes"))
    changes = authorized + proposed
    if changes:
        view.add("authorized_changes" if authorized else "proposed_changes")
        actions = {"retire": ("删除", "Removed"), "replace": ("替换", "Replaced"),
                   "add": ("增加", "Added"), "change_scope": ("改变范围或目标", "Changed scope or goal"),
                   "change_authority": ("改变检查工具", "Changed check tools"), "advance_version": ("更新版本", "Advanced version")}
        for change in changes:
            if not details and change.get("path") == "/version":
                continue
            def describe(item):
                if not details and isinstance(item, dict) and "statement" in item:
                    text = view.text(item["statement"])
                    if "operator" in item:
                        operator = item["operator"]
                        text += " (" + view.operand(item.get("left")) + " " + (choose(OPERATORS[operator], language) if operator in OPERATORS else str(operator)) + " " + view.operand(item.get("right")) + ")"
                    return text
                if isinstance(item, list) and all(isinstance(entry, (str, int, float, bool)) or entry is None for entry in item):
                    return "; ".join(view.text(entry) for entry in item)
                return view.text(item)
            action = change.get("required_action", "")
            view.add("change", action=choose(actions[action], language) if action in actions else str(action),
                     path=change.get("path", view.t("unknown")), before=describe(change.get("before")), after=describe(change.get("after")))
    if _objects(value.get("decisions")):
        view.add("decisions")
        actions = {"retire": ("同意删除", "approve removal"), "replace": ("同意替换", "approve replacement"),
                   "add": ("同意增加", "approve addition"), "change_scope": ("同意改变目标或范围", "approve scope or goal change"),
                   "change_authority": ("同意改变检查工具", "approve check tool change"), "advance_version": ("同意更新版本", "approve version change")}
        for decision in _objects(value["decisions"]):
            action = decision.get("action", view.t("unknown"))
            view.add("decision", id=decision.get("change_id", view.t("unknown")),
                     action=choose(actions[action], language) if action in actions else str(action), reason=view.text(decision.get("reason", view.t("unknown"))))
    if context and isinstance(context.get("open_questions"), list) and context["open_questions"]:
        view.add("questions", value=view.join_items(view.text(item) for item in context["open_questions"]))
    if "execution_status" in value:
        view.add("execution", value=view.state(value["execution_status"]))
    for field in ("status", "recorded_status", "stop_reason"):
        if field in value:
            view.add(field, value=view.state(value[field]))
    if "delivery_eligible" in value:
        view.add("eligible" if value["delivery_eligible"] is True else "ineligible" if value["delivery_eligible"] is False else "unknown_eligibility")
    if value.get("destination"):
        view.add("destination", value=value["destination"])
    elif value.get("status") == "DELIVERED" or "receipt" in value:
        view.add("receipt_only")
    elif candidate.get("root") == "artifact" and "request_sha256" in value and "contract_revision" in value:
        view.add("receipt_scope")
    elif verdict is not None:
        view.add("no_delivery")
    if diagnosis_task and not _is_contract(value):
        if not method_summary and verdict is None:
            view.add("diagnosis")
        for diagnosis in diagnoses:
            view.add("diagnosis_row", id=diagnosis.get("id", view.t("unknown")), status=view.state(diagnosis.get("status", "UNKNOWN")), scope=view.text(diagnosis.get("scope", view.t("unknown"))))
            for hypothesis in _objects(diagnosis.get("hypotheses")):
                statement = view.text(hypothesis.get("statement", hypothesis.get("id", view.t("unknown"))))
                if isinstance(diagnosis.get("id"), str) and isinstance(hypothesis.get("id"), str):
                    view.hypotheses[diagnosis["id"], hypothesis["id"]] = statement
                state = view.state(hypothesis.get("status", "UNKNOWN"))
                view.lines.append(f"  - {state} ｜ {statement}" if language == "zh" else f"  - {state} — {statement}")
    for reason in value.get("reasons", []) if isinstance(value.get("reasons"), list) else []:
        code = reason.get("code", "") if isinstance(reason, dict) else str(reason)
        if not details and code == "M_" + str(verdict):
            continue
        if not details and bound and code in {"ACCEPTANCE_ASSERTION_FAILED", "ACCEPTANCE_PASS"}:
            continue
        if not details and verdict == "PENDING" and isinstance(reason, dict) and code == "ACCEPTANCE_EVIDENCE_PENDING" and not reason.get("requirement_id") and reason.get("message") == "Execution or required Evidence is not complete enough for a verdict.":
            # The headline already states this generic reason. Individual missing
            # facts and unresolved checks remain visible below; details keeps the code.
            continue
        if code in REASONS:
            view.lines.append("- " + choose(REASONS[code], language) + f" [{code}]")
        elif code.startswith("PROOF_RECORD_CHANGED:"):
            view.add("changed_proof", value=code.split(":", 1)[1])
        elif code.startswith("INVALID_OR_MISSING_RECORD:"):
            view.add("invalid_record")
            view.add("technical", value=code)
        elif code.startswith("M_") and code[2:] in VERDICTS:
            view.lines.append("- " + choose(VERDICTS[code[2:]], language) + f" [{code}]")
        else:
            view.add("original_reason", value=reason.get("message", code or view.value(reason)) if isinstance(reason, dict) else code)
    for field in ("missing_evidence", "questions"):
        if isinstance(value.get(field), list) and value[field]:
            view.add(field, value=view.join_items(view.text(item) for item in value[field]))
    plan = bound.result["plan"] if bound else value.get("plan") if isinstance(value.get("plan"), dict) else {}
    planned_rules = {rule.get("id"): rule for field in ("sufficiency_rules", "integrity_rules", "assertions") for rule in _objects(plan.get(field))}
    descriptions = {}
    if context:
        for item in _objects(context.get("obligations")):
            descriptions[item.get("id")] = item.get("statement")
            descriptions["obligation-" + str(item.get("id"))] = item.get("statement")
    grouped_count = 0
    visible_ids = set()
    if rows:
        important = [row for row in rows if row.get("status") != "PASS" and row.get("id") not in highlights
                     and (not is_observation(row) or row.get("status") != "FAIL")]
        visible = rows if details else important
        visible_ids = {row.get("id") for row in visible}
        if visible:
            view.add("rules")
        groups = {}
        if not details:
            for row in visible:
                key = _missing_reading_key(row)
                if key is not None:
                    groups.setdefault(key, []).append(row)
        shown = set()
        for row in visible:
            key = _missing_reading_key(row) if not details else None
            if key is not None and len(groups[key]) > 1:
                if key not in shown:
                    view.missing_group(groups[key], key)
                    grouped_count += len(groups[key])
                    shown.add(key)
            else:
                view.rule(row, descriptions, planned_rules)
        if grouped_count:
            view.add("group_details", count=grouped_count)
        if len(rows) > len(visible) and not bound:
            view.add("more_rules", count=len(rows) - len(visible))
    elif context and _is_contract(value):
        view.add("planned_rules")
        for item in _objects(context.get("obligations")):
            operator = item.get("operator", view.t("unknown"))
            view.add("planned_rule", name=view.text(item.get("statement", item.get("id", view.t("unknown")))), id=item.get("id", ""),
                     left=view.operand(item.get("left")), right=view.operand(item.get("right")), operator=choose(OPERATORS[operator], language) if operator in OPERATORS else str(operator))
    if isinstance(coverage, dict):
        if details:
            view.add("quantity", evaluated=view.value(coverage.get("evaluated", view.t("unknown"))), expected=view.value(coverage.get("expected", view.t("unknown"))))
        if coverage.get("unresolved"):
            unresolved = coverage["unresolved"]
            if grouped_count and isinstance(unresolved, list) and all(item in visible_ids for item in unresolved):
                if len(unresolved) != grouped_count:
                    view.add("unresolved_count", count=len(unresolved))
            else:
                view.add("unresolved", value="; ".join(map(str, unresolved)) if isinstance(unresolved, list) else view.value(unresolved))
    facts = value.get("facts")
    if isinstance(facts, dict):
        visible = facts if details else {key: item for key, item in facts.items() if item is False or item is None}
        if visible:
            view.add("facts")
            for key, item in visible.items():
                name = choose(FACT_NAMES[key], language) if key in FACT_NAMES else key
                view.lines.append(f"- {name} [{key}]: {view.value(item)}")
        if len(facts) > len(visible):
            view.add("other_facts", count=len(facts) - len(visible))
    if context:
        for field in ("assumptions", "exclusions"):
            if isinstance(context.get(field), list) and context[field]:
                items = [view.text(item) for item in context[field]]
                view.add(field, value=items[0] if len(items) == 1 else "\n  • " + "\n  • ".join(items))
    for limitation in method.get("limitations", []) if isinstance(method.get("limitations"), list) else []:
        view.add("limitation", value=view.text(limitation))
    if rows:
        view.lines.extend(report_identity(value, context, bound, zh))
    if bound:
        view.add("raw_paths" if details else "detail_hint")

    def child_report(child, supplied):
        attempt = None
        if demo_root is not None and isinstance(child.get("request"), dict) and "ledger" in child:
            try:
                attempt = demo_attempt(demo_root, child)
            except RecordMismatch as exc:
                view.lines.append(render_error({"error": "RecordMismatch", "detail": str(exc)}, language=language))
        return render_report(child, contract=supplied, language=language, details=details,
                             bound=attempt, operation=operation, _nested=True)

    for key in ("broken", "repaired", "delivery", "receipt", "feedback"):
        if isinstance(value.get(key), dict):
            view.add(key)
            view.lines.append(child_report(value[key], context if key != "receipt" else None))
    if isinstance(value.get("results"), dict):
        for name, child in value["results"].items():
            if isinstance(child, dict):
                view.add("case", value=name)
                view.lines.append(child_report(child, context))
    for index, child in enumerate(attempts, start=1):
        view.add("case", value=child.get("name", child.get("attempt_id", str(index))))
        view.lines.append(child_report(child, context))
    for field in ("root", "workspace", "path", "proposal_id", "revision"):
        if isinstance(value.get(field), (str, int)):
            view.add(field, value=value[field])
    if isinstance(value.get("contract"), str):
        view.add("contract_path", value=value["contract"])
    if source is not None:
        view.add("source", value=source)
    if not _nested and operation == "read":
        view.add("time")
    return "\n".join(view.lines)


def render_file(path, *, contract_path=None, language="zh", details=False):
    """Read the explicitly named files only, without creating a task store."""
    path = Path(path)
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    contract = json.loads(Path(contract_path).read_text(encoding="utf-8-sig")) if contract_path is not None else None
    return render_report(value, source=path, contract=contract, language=language, details=details)


def render_attempt(path, *, language="zh", details=False):
    """Read one complete retained attempt without executing or changing it."""
    bound = load_attempt(path)
    return render_report(bound.result, source=path, bound=bound, language=language, details=details)
