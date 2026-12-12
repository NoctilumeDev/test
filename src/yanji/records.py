"""Read a JSON value without opening its references or changing any decision."""

from __future__ import annotations

import copy
import json
from typing import NamedTuple


def dumps(value) -> str:
    """Format CLI output. Storage and digest calculations use their own serializers."""
    return json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)


class _Layout(NamedTuple):
    title: tuple[str, str]
    identifiers: str = ""
    timestamps: str = ""
    result: str = ""


_RUN = "task_id attempt_id contract_sha256 tools_sha256 candidate_sha256"
_DELIVERY = "task_id attempt_id delivery_id contract_revision contract_sha256 destination"
_LAYOUTS = {
    "reconciliation": _Layout(("验收和交付记录哪里对不上，哪些地方还没查清",
                               "Differences and gaps in the check and delivery records"),
                              "task_id", "generated_at", "scope progress findings limits"),
    "contract": _Layout(("任务要求和检查范围", "Requirements and scope"), "id version"),
    "status": _Layout(("任务系统返回的验收状态", "Acceptance status returned by the task runner"),
                      "task_id revision", "", "status recorded_status m_verdict delivery_eligible"),
    "demo": _Layout(("转账示例修复前后的检查结果", "Transfer checks before and after the fix")),
    "diagnosis_demo": _Layout(("排查示例只检查原因有没有找对，程序仍有错误。",
                               "This example checks the diagnosis. The bug remains in the program.")),
    "task": _Layout(("任务上次保存的状态", "Last saved task state"),
                    "id revision latest_attempt contract_sha256", "", "status"),
    "event": _Layout(("任务中的一次操作", "One event in the task history"),
                     "id sequence kind previous_sha256", "created_at"),
    "revision_proposal": _Layout(("修改要求的提议，还没核实是否获批",
                                  "Proposed change to the requirements. Approval has not been checked."),
                                 "task_id proposal_id base_revision base_contract_sha256 contract_sha256 proposal_sha256",
                                 "created_at expires_at"),
    "revision_authorization": _Layout(("修改要求的授权记录，尚未核验签名和有效期",
                                       "Record of permission to revise requirements. Signature and expiry unchecked."),
                                      "task_id proposal_id proposal_sha256 signer_fingerprint", "issued_at expires_at"),
    "agent_request": _Layout(("交给 Agent 的任务和上轮反馈", "Instructions and previous feedback for the agent"),
                             "task_id revision original_contract_sha256"),
    "agent_reply": _Layout(("Agent 的回复，还要另查验收结果", "Agent reply. Check the verification result separately."),
                           result="action"),
    "process": _Layout(("本机命令的运行情况", "What happened to a local command"), "pid", "started_at finished_at",
                       "returncode timed_out aborted launch_error"),
    "agent_process": _Layout(("本机启动的进程", "Process started locally"), "pid",
                             result="status returncode elapsed_ms reason"),
    "tool_selection": _Layout(("检查时选用的工具", "Tools selected for the checks"), "sha256"),
    "checker": _Layout(("要运行的检查程序和配置", "Checker and its configuration"), "kind sha256"),
    "plan": _Layout(("事先确定的检查规则和范围", "Check rules and scope agreed in advance"), "plan_id version"),
    "file_list": _Layout(("验收时保存的文件清单", "Files saved during verification"), "acceptance_id"),
    "evidence_list": _Layout(("验收引用的证据清单", "Evidence referenced by verification"), "acceptance_id"),
    "experiment": _Layout(("实验要求和适用范围", "Experiment requirements and scope"), "id version"),
    "experiment_request": _Layout(("转账实验的初始条件", "Starting conditions for the transfer experiment"),
                                  "candidate_sha256 observer_sha256", "started_at"),
    "trial": _Layout(("一次对照实验的记录", "Observations from one trial")),
    "snapshot": _Layout(("同一笔转账前后的账目", "Balances and entries before and after a transfer"), "business_id"),
    "snapshots": _Layout(("不同转账场景的账目", "Account records by transfer scenario")),
    "experiment_readings": _Layout(("实验读数和运行情况", "Readings and experiment status"), result="execution_complete"),
    "concurrency": _Layout(("两个进程是否同时就绪", "Were both processes ready at once?"),
                           "pids", "observed_at", "both_ready_and_alive"),
    "acknowledgment": _Layout(("调用方有没有收到确认", "Did the caller receive confirmation?"),
                              "retry_business_id", "observed_at", "caller_received_ack"),
    "check_request": _Layout(("本次要检查的文件和工具", "Files and tools selected for this check"),
                             _RUN, "created_at"),
    "observation": _Layout(("检查工具记录的结果", "What the checker observed"),
                           result="execution_complete"),
    "observations": _Layout(("各项检查的记录", "Observations by checker")),
    "evidence": _Layout(("提交给验迹的证据", "Evidence submitted to Yanji"),
                        "evidence_type", "captured_at"),
    "acceptance_report": _Layout(("验迹给出的验收结果", "Yanji’s acceptance decision"),
                                 "acceptance_id", "created_at", "verdict execution_status"),
    "check_result": _Layout(("任务系统保存的检查结果", "Check result saved by the task runner"),
                            result="m_verdict execution_status coverage"),
    "check_receipt": _Layout(("本次检查保存了哪些文件", "Files saved for this check"),
                             "contract_sha256 tools_sha256", "", "m_verdict execution_status"),
    "delivery_request": _Layout(("请求把文件导出到哪里", "Requested export destination"),
                                _DELIVERY, "created_at"),
    "delivery_input": _Layout(("交付系统实际收到的结果", "Decision received by the delivery system"),
                              _DELIVERY + " candidate_sha256", "created_at",
                              "m_verdict execution_status delivery_eligible"),
    "delivery_receipt": _Layout(("准备导出的文件清单", "Files listed in the export receipt"),
                                "task_id attempt_id contract_revision contract_sha256 request_sha256",
                                "created_at", "m_verdict delivery_eligible"),
    "delivery_outcome": _Layout(("交付系统记录的导出结果", "Export outcome recorded by the delivery system"),
                                _DELIVERY + " candidate_sha256 receipt_sha256", "created_at",
                                "status verification_started published"),
    "export": _Layout(("导出命令返回的记录", "Record returned by the export command"),
                      "attempt_id destination candidate_sha256 contract_sha256 receipt_sha256"),
    "unknown": _Layout(("无法识别记录格式，原始内容见 original。",
                        "Unknown format. See original for the full value.")),
}


def _observation(value) -> bool:
    return isinstance(value, dict) and {"facts", "fact_validity", "execution_complete"} <= value.keys()


def _kind(record: dict) -> str:
    # Recognize layouts only. A filename or an isolated PASS cannot establish a verdict.
    keys = record.keys()
    if record.get("schema_version") == "yanji-reconciliation/1":
        return "reconciliation"
    if record.get("kind") == "scripted-agent-protocol-demo-with-real-sqlite-verification":
        return "demo"
    if record.get("kind") == "real-sqlite-controlled-diagnosis-and-counterexamples":
        return "diagnosis_demo"
    if {"recorded_status", "task_id", "attempts", "delivery_eligible"} <= keys:
        return "status"
    if {"delivery_id", "destination", "task_id"} <= keys:
        if "published" in keys or "verification_started" in keys:
            return "delivery_outcome"
        if "delivery_eligible" in keys or "m_verdict" in keys:
            return "delivery_input"
        if {"attempt_id", "contract_revision", "contract_sha256"} <= keys:
            return "delivery_request"
        return "unknown"
    if record.get("report_kind") == "ACCEPTANCE" and "rule_results" in keys:
        return "acceptance_report"
    if {"goal", "obligations", "checks", "scope"} <= keys:
        return "contract"
    if {"latest_attempt", "attempts", "revision", "workspace"} <= keys:
        return "task"
    if {"sequence", "previous_sha256", "kind", "data"} <= keys:
        return "event"
    if {"task_id", "proposal_id", "proposal_sha256"} <= keys:
        if {"decisions", "signature", "issued_at"} <= keys:
            return "revision_authorization"
        if {"base_contract_sha256", "contract_sha256", "changes"} <= keys:
            return "revision_proposal"
    if {"protocol", "feedback", "task_id", "contract", "revision"} <= keys:
        return "agent_request"
    if record.get("action") in ("ask", "blocked", "candidate") and keys <= {"action", "questions", "reason"}:
        return "agent_reply"
    if record.get("plan_kind") == "ACCEPTANCE" and {"plan_id", "assertions", "seal"} <= keys:
        return "plan"
    if record.get("bundle_kind") == "ACCEPTANCE" and {"acceptance_id", "files"} <= keys:
        return "file_list"
    if record.get("manifest_kind") == "ACCEPTANCE_EVIDENCE" and {"acceptance_id", "artifacts"} <= keys:
        return "evidence_list"
    if {"candidate", "request", "request_sha256", "delivery_eligible"} <= keys:
        return "delivery_receipt"
    if {"receipt", "destination", "receipt_sha256", "candidate"} <= keys:
        return "export"
    if {"candidate", "files", "request", "tools_sha256"} <= keys:
        return "check_receipt"
    if {"ledger", "coverage", "plan"} <= keys:
        return "check_result"
    if {"attempt_id", "task_id", "candidate_sha256", "tools_sha256"} <= keys:
        return "check_request"
    if {"evidence_type", "metadata", "facts"} <= keys:
        return "evidence"
    if _observation(record):
        return "observation"
    if record and all(_observation(value) for value in record.values()):
        return "observations"
    if {"pid", "command", "returncode", "timed_out", "stdout_sha256"} <= keys:
        return "process"
    if {"pid", "argv", "returncode", "elapsed_ms", "cleanup"} <= keys:
        return "agent_process"
    if {"authorities", "identity", "sha256"} <= keys:
        return "tool_selection"
    if record.get("kind") == "command" and {"spec", "pack", "executable", "sha256"} <= keys:
        return "checker"
    if {"id", "purpose", "required_facts", "minimum_closure", "experiment_preconditions"} <= keys:
        return "experiment"
    if {"initial_balance", "amount", "observer_sha256", "candidate_sha256", "sqlite"} <= keys:
        return "experiment_request"
    if {"rows", "facts", "command", "stdout", "stderr"} <= keys:
        return "trial"
    if {"business_id", "before", "after"} <= keys and all(
            isinstance(record[k], dict) and {"accounts", "ledger"} <= record[k].keys() for k in ("before", "after")):
        return "snapshot"
    if {"lost_ack", "lost_ack_after_first", "normal", "concurrent", "rollback"} <= keys:
        return "snapshots"
    if {"execution_complete", "facts", "observations", "scenario_validity"} <= keys:
        return "experiment_readings"
    if {"observed_at", "both_ready_and_alive", "pids"} <= keys:
        return "concurrency"
    if {"observed_at", "caller_received_ack", "retry_business_id"} <= keys:
        return "acknowledgment"
    return "unknown"


_NOTES = {
    "identifiers": ("用编号和摘要核对任务、版本和同一次操作。", "Use IDs and digests to match the task, version and run."),
    "timestamps": ("各项时间分别对应不同操作。", "Each time refers to a particular operation."),
    "result": ("这里只摘录文件里的说法，未重新验收。", "Values reported by this file. No checks were rerun."),
    "task_id": ("这次任务的编号。", "Which task this record belongs to."),
    "attempt_id": ("哪一轮验收。", "Which verification attempt this refers to."),
    "delivery_id": ("哪一次交付。同一版本可以交付多次。", "A single delivery. One version can have several deliveries."),
    "contract_sha256": ("这次用的是哪份要求。", "Digest identifying the requirements used for this run."),
    "candidate_sha256": ("被检查的程序版本。", "Digest identifying the program under review."),
    "tools_sha256": ("本轮检查工具的摘要。", "Digest of the tools selected for this run."),
    "source": ("文件名和记录自报的来源都不能证明记录真实。",
               "The file name and the stated source do not authenticate this record."),
    "missing": ("这里只列出这份记录能看出的缺项。空列表不能证明材料齐全。",
                "Only gaps visible in this record appear here. An empty list cannot prove completeness."),
    "original": ("保留所有原始字段和值。核对文件内容或签名时，请用原文件。",
                 "All original fields and values. Use the original file to check bytes or signatures."),
    "generated_at": ("生成对账报告的时间。报告不会自动更新。",
                     "When the report was generated. It does not update itself."),
    "progress": ("各处的记录查到了哪里。", "How far the review got with each set of records."),
    "findings": ("对账发现的问题，由你决定怎么处理。",
                 "Problems the review found. You decide how to respond."),
    "limits": ("哪些情况还不能确认。", "What this report cannot establish."),
    "scope": ("这次检查的范围。", "Scope of this check."),
    "agent_runs": ("保存下来的助手运行记录。", "Saved records of agent runs."),
    "attempts": ("每次验收的记录。", "Records of verification attempts."),
    "deliveries": ("每次交付的记录。", "Records of delivery attempts."),
    "created_at": ("这份记录的创建时间。", "When this record was created."),
    "absent_fields": ("这种格式通常会写明，但此处没写的主要字段。",
                      "Key fields this format usually includes but this record omits."),
    "sequence": ("只表示这项任务内的先后顺序。", "Order within this task only."),
    "checks": ("用哪些工具检查。", "Which checkers to run."),
    "verdict": ("验迹在这一份报告中给出的结论。", "Decision stated in this acceptance report."),
    "m_verdict": ("此处记下的验收结论，可以与验迹的原始报告核对。",
                  "Decision recorded here. Compare it with the original acceptance report."),
    "recorded_status": ("上次保存的状态，本次复查的结果见 status。",
                        "Last saved state. See status for the state after the recheck."),
    "obligations": ("每一项必须满足的要求。", "Requirements the checks must test."),
    "open_questions": ("还有什么需要问清楚。", "Questions still open."),
    "execution_complete": ("检查是否结束。检查结束也可能有错误。",
                           "Whether the check finished. It can finish with a failure."),
    "execution_status": ("检查运行到哪一步。运行结束不代表通过。",
                         "How far the checks ran. A completed check can fail."),
    "fact_validity": ("只有明确标为 true 的字段才会作为证据提交。",
                      "Only fields marked true qualify for submission as evidence."),
    "raw_evidence": ("原始材料的清单。此处没有打开清单中的文件。",
                     "References to the original material. This view does not open those files."),
    "coverage": ("complete 表示每项要求都有明确结果，其中可能有未通过的项。",
                 "complete means every requirement has a definite result. Some may have failed."),
    "ledger": ("逐条查看要求和检查结果。", "Each requirement and its recorded result."),
    "rule_results": ("验迹逐项判断的结果。", "Yanji’s decision for each rule."),
    "subject": ("这次检查的是哪个版本。", "Which version the check covered."),
    "plan": ("检查时采用的规则和范围。", "The rules and scope used for this check."),
    "metadata": ("这份记录写明的采集方式和相关编号。", "How this record describes collection and its IDs."),
    "method": ("排查原因和修好程序要分开看。", "A diagnosis can pass while the bug remains."),
    "delivery_eligible": ("是否符合导出条件。文件是否已导出要另查。",
                          "Whether the files qualified for export. Check separately whether they were exported."),
    "published": ("交付系统是否报告已导出。请另查目标目录里的文件。",
                  "Whether the delivery system reported an export. Check the destination separately."),
    "candidate": ("文件清单和内容摘要。", "File list and content hashes."),
    "request": ("这份记录引用的请求。", "The request referenced in this record."),
    "previous_sha256": ("上一条任务记录的摘要。第一条没有上一条。", "Digest of the preceding event, null for the first."),
    "issued_at": ("这份授权写明的签发时间。", "Issue time stated in this permission record."),
    "expires_at": ("到期后不能再用这份记录授权。", "Expiry time for this proposal or permission."),
    "changes": ("这里列的是提议修改的内容。", "Changes proposed for review."),
    "decisions": ("这里列出各项答复。是否生效要查实际执行时的记录。",
                  "Recorded responses. Check which permissions applied when the action ran."),
    "returncode": ("命令退出时给出的编号。即使是 0，也要另看验收结果。",
                   "Exit code of the command. Even a zero exit code does not establish acceptance."),
    "started_at": ("记录的开始时间。", "Recorded start time."),
    "finished_at": ("记录的结束时间。", "Recorded finish time."),
    "observed_at": ("检查工具写下的观察时间。", "Observation time reported by the checker."),
    "seal": ("保存的检查计划摘要。阅读时没有重新验算。", "Saved plan digest. This view does not recalculate it."),
    "files": ("清单列出的文件，需另查原件。", "Listed files. Inspect the originals separately."),
    "artifacts": ("清单里列出的材料。", "Materials listed in this record."),
    "business_id": ("用这个编号核对同一笔业务。", "Use this ID to compare records of the same operation."),
    "facts": ("检查工具提供的读数。哪些可用于判断要按要求核对。", "Readings from the checker. Check which ones qualify."),
    "action": ("Agent 提交程序、提问或说明受阻。", "The agent submits work, asks a question or reports a blocker."),
    "before": ("操作前的记录。", "Record before the operation."),
    "after": ("操作后的记录。", "Record after the operation."),
}


def _pick(record: dict, fields: str) -> dict:
    return {key: record[key] for key in fields.split() if key in record}


def _identifiers(record: dict, kind: str) -> dict:
    ids = _pick(record, _LAYOUTS[kind].identifiers)
    # Keep nested IDs separate. Selecting one would hide disagreeing records.
    if kind == "acceptance_report":
        for name in ("subject", "plan"):
            if isinstance(record.get(name), dict):
                ids[name] = _pick(record[name], "id version sha256 source_ref")
    if kind == "check_result" and isinstance(record.get("plan"), dict):
        specs = record["plan"].get("observation_specs")
        if isinstance(specs, list):
            ids["checks"] = [_pick(spec["coordinates"], "check_id " + _RUN) for spec in specs
                             if isinstance(spec, dict) and isinstance(spec.get("coordinates"), dict)]
    if kind == "evidence" and isinstance(record["metadata"], dict):
        observation = record["metadata"].get("veritrail_observation")
        if isinstance(observation, dict):
            ids["observation"] = _pick(observation, "collection_session_id plan_digest facts_digest")
    if kind in ("delivery_receipt", "check_receipt", "delivery_input", "status"):
        if isinstance(record.get("request"), dict):
            ids["request"] = _pick(record["request"], _RUN)
        if isinstance(record.get("candidate"), dict):
            ids["candidate"] = _pick(record["candidate"], "sha256")
    return ids


def _description(kind, record, result, missing, index):
    """Report what a single file says. Never infer a verdict or a completed action."""
    def say(zh, en):
        return (zh, en)[index]

    title = _LAYOUTS[kind].title[index]
    code = result.get("verdict", result.get("m_verdict"))
    if code in ("PASS", "FAIL", "PENDING", "INCONCLUSIVE", "UNAVAILABLE"):
        label = {"PASS": "通过", "FAIL": "未通过", "PENDING": "还缺结果",
                 "INCONCLUSIVE": "无法判断", "UNAVAILABLE": "没有可用结果"}[code]
        if kind == "delivery_input":
            title = say(f"交付系统收到的结果是{label}（{code}）。是否导出要另查。",
                        f"Delivery received {code}. Check the destination to see what was exported.")
        elif kind == "delivery_receipt":
            title = say(f"收据写着{label}（{code}）。仅凭收据还不能确认文件已导出。",
                        f"The receipt says {code}. It does not confirm that the files were exported.")
        else:
            title = say(f"{title}为{label}（{code}）。", f"{title} — {code}.")
        rows = result.get("checks")
        if isinstance(rows, list):
            passed = sum(row.get("status") == "PASS" for row in rows)
            failed = sum(row.get("status") == "FAIL" for row in rows)
            other = len(rows) - passed - failed
            title += say(f"文件列了 {len(rows)} 项，{passed} 项相符，{failed} 项不符，{other} 项没有明确结果。",
                         f" Of {len(rows)} listed comparisons, {passed} matched, {failed} did not and {other} are unresolved.")
            coverage = result.get("coverage")
            expected = coverage.get("expected") if isinstance(coverage, dict) else None
            if type(expected) is int and expected >= 0 and expected != len(rows):
                title += say(f"原定 {expected} 项，清单数量对不上，不能据此确认全部通过。",
                             f" The list does not match the {expected} expected entries. It cannot establish a full pass.")
            if any("rule_result" in row and row.get("status") != row["rule_result"].get("status") for row in rows):
                title += say("部分检查项和对应的原始结果不一致。", " Some entries disagree with their underlying results.")
        if kind == "delivery_input" and record.get("delivery_eligible") is False:
            title += say("记录写明这次不符合导出条件。", " The record says this export was ineligible.")
        if kind == "check_result" and isinstance(record.get("method"), dict) and record["method"].get("diagnoses"):
            title += say("这里包含原因排查，不能据此认定程序已修好。", " The record includes a diagnosis. It does not confirm a fix.")
    elif kind == "delivery_outcome":
        if record.get("published") is True:
            title = say("交付系统记下了导出。文件现在是否相同，要打开交付目录核对。",
                        "The delivery system recorded an export. Inspect the folder to check the files now.")
        elif record.get("published") is False:
            title = say("交付系统记录为没有导出。仍要检查是否留下临时文件。",
                        "Delivery reported no export. Check for leftover temporary files.")
        if record.get("status") == "ERROR":
            title += say(" 交付过程报错。", " The delivery process reported an error.")
        elif record.get("status") == "INTERRUPTED":
            title += say(" 交付中断。", " Delivery was interrupted.")
        elif record.get("status") == "BLOCKED":
            title += say(" 交付系统拒绝了这次导出。", " Delivery refused this export.")
    elif kind == "contract" and isinstance(record["obligations"], list):
        n = len(record["obligations"])
        title = say(f"合同列了 {n} 项要求。是否满足要看验收报告。",
                    f"The contract lists {n} requirements. See the verification report for results.")
    elif kind == "reconciliation" and isinstance(record.get("findings"), list):
        n = len(record["findings"])
        title = say(f"这次对账列出 {n} 处差异或待核实事项。对账不决定是否交付。",
                    f"Reconciliation listed {n} differences or gaps. It cannot authorize delivery.")
    elif kind == "event" and record.get("kind") == "DELIVERY_FINISHED":
        title = say("这次交付已结束。请分别核对验迹发出的结果、交付端收到的结果和实际文件。",
                    "Delivery ended. Compare the original verdict, the received verdict and the actual files.")
    if missing["absent_fields"]:
        title += say(" 缺少部分字段，见 missing。", " Some fields are absent. See missing.")
    if missing.get("missing_evidence") or missing.get("unresolved"):
        title += say(" 还有缺证或未确定的项目，见 missing。", " Some evidence or results are missing. See missing.")
    return title


def describe(value, *, language="zh", source=None) -> dict:
    """Build a display copy. Never run checks, open paths, or grant delivery permission."""
    if language not in ("en", "zh"):
        raise ValueError("language must be 'en' or 'zh'")
    index = 0 if language == "zh" else 1
    original = copy.deepcopy(value)
    record = original if isinstance(original, dict) else {}
    kind = _kind(record)
    layout = _LAYOUTS[kind]
    identifiers = _identifiers(record, kind)
    timestamps = _pick(record, layout.timestamps)
    result = _pick(record, layout.result)
    expected = (layout.identifiers, layout.timestamps, layout.result)
    missing = {"absent_fields": [key for group in expected for key in group.split() if key not in record]}
    if kind in ("status", "delivery_input", "check_result", "acceptance_report", "delivery_outcome"):
        result.update(_pick(record, "execution_status reasons error detail"))
    if kind in ("acceptance_report", "check_result", "status"):
        rows = record.get("rule_results" if kind == "acceptance_report" else "ledger")
        if isinstance(rows, list):
            result["checks"] = []
            for row in rows:
                if not isinstance(row, dict):
                    result["checks"].append({})
                    continue
                item = _pick(row, "id status")
                if isinstance(row.get("rule_result"), dict):
                    item["rule_result"] = _pick(row["rule_result"], "id status")
                result["checks"].append(item)
    if kind in ("demo", "diagnosis_demo"):
        runs = _pick(record, "broken repaired") if kind == "demo" else record.get("results")
        if isinstance(runs, dict):
            result["runs"] = [{"name": name, **_pick(run, "m_verdict execution_status delivery_eligible reasons")}
                              for name, run in runs.items() if isinstance(run, dict)]
        if kind == "diagnosis_demo":
            result.update(_pick(record, "note"))
    if kind == "reconciliation":
        missing["absent_fields"].extend(key for key in ("attempts", "deliveries", "agent_runs")
                                        if key not in record)
    if kind == "event" and isinstance(record.get("data"), dict):
        ids = _pick(record["data"], "delivery_id attempt_id request_sha256 outcome_sha256 source_sha256 received_sha256")
        if ids:
            identifiers["data"] = ids
    if kind == "agent_reply":
        result.update(_pick(record, "questions reason"))
    if kind == "acceptance_report":
        missing.update(_pick(record, "missing_evidence"))
    if kind == "check_result" and isinstance(record["coverage"], dict):
        missing.update(_pick(record["coverage"], "unresolved"))
    if "request" in identifiers and "created_at" in record["request"]:
        timestamps["request"] = _pick(record["request"], "created_at")
    if kind == "observations":
        result["checks"] = [{"check_id": key, "execution_complete": row["execution_complete"]}
                            for key, row in record.items()]

    notes = {key: _NOTES[key][index] for key in (
        "source", "identifiers", "timestamps", "result", "missing", "absent_fields", "original")}
    if kind not in ("unknown", "observations"):
        notes.update({key: text[index] for key, text in _NOTES.items() if key in record})
    if kind == "event" and record.get("kind") == "DELIVERY_FINISHED":
        notes["source_sha256"] = ("结束时保存的验迹原始报告文件摘要。", "Digest of the original verdict file at delivery close.")[index]
        notes["received_sha256"] = ("结束时保存的接收记录文件摘要。另查两边的结论是否一致。",
                                    "Digest of the received file at delivery close. Compare the two verdicts separately.")[index]
    if kind == "evidence" and "captured_at" in record:
        if record.get("source") == "yanji-observer/1":
            notes["captured_at"] = ("这里沿用请求创建时间。实际观察时间还要另查。",
                                    "This copies the request time. Check separately when the observation occurred.")[index]
        else:
            notes["captured_at"] = ("记录给出的时间，具体含义由来源说明。",
                                    "Time supplied by the source. Check how that source defines it.")[index]
    origin = {"input": str(source) if source is not None else None}
    if "schema_version" in record:
        origin["record_version"] = record["schema_version"]
    if "source" in record:
        origin["declared_source"] = record["source"]
    return {
        "schema_version": "yanji-record-view/1",
        "record_type": kind,
        "language": language,
        "description": _description(kind, record, result, missing, index),
        "source": origin,
        "identifiers": identifiers,
        "timestamps": timestamps,
        "result": result,
        "missing": missing,
        "field_notes": notes,
        "original": original,
    }
