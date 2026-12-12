"""Explain the saved results without changing or combining their verdicts."""
from __future__ import annotations

from . import __version__


def render_reconciliation(report: dict, language: str = "zh", details: bool = False, *, saved=False) -> str:
    def say(zh, en):
        return en if language == "en" else zh

    def title():
        for row in report["deliveries"]:
            if (row["source_verdict"] == "FAIL" and row["received_verdict"] == "PASS"
                    and row["published"] is True and row["readback"] == "MATCH"):
                return say("验收没通过，但程序已经导出。", "The program failed its checks but was exported anyway.")
        if any(d["readback"] == "CHANGED" for d in report["deliveries"]):
            return say("导出目录里的文件和验收时不同。", "The files in the export differ from the files checked.")
        if report["findings"]:
            return say("有记录对不上，或有些情况还查不清。", "Some records disagree or could not be checked.")
        if not report["attempts"]:
            return say("还没找到验收记录。", "No checks were found.")
        if not report["deliveries"]:
            return say("查了验收记录，没找到交付记录。", "Reviewed the checks. No delivery records were found.")
        return say("这次核对的记录没有发现差异。", "No differences found in the records reviewed.")

    def verdict(value):
        return {"PASS": say("通过 (PASS)", "PASS"), "FAIL": say("未通过 (FAIL)", "FAIL"),
                "PENDING": say("还缺结果 (PENDING)", "PENDING"),
                "INCONCLUSIVE": say("无法判断 (INCONCLUSIVE)", "INCONCLUSIVE"),
                "UNAVAILABLE": say("没有可用结果", "unavailable")}.get(value, say("没有记录", "no record"))

    reads = {
        "MATCH": say("文件和验收时相同", "files match the checked version"),
        "CHANGED": say("文件和验收时不同", "files differ from the checked version"),
        "MISSING": say("找不到文件", "files missing"),
        "UNREADABLE": say("无法核对文件", "could not read the files"),
        "NOT_REQUESTED": say("没查导出目录", "export folder not inspected"),
        "NOT_PUBLISHED": say("未确认有文件导出", "no export confirmed"),
    }
    progress = report["progress"]
    seq = progress.get("last_event_sequence")
    when = progress.get("last_event_at") or "—"
    last = progress.get("last_read_at") or "—"
    lines = [title()]
    if saved:
        lines.append(say("这是保存的对账报告，本次没有重新核对文件。",
                         "This is a saved report. The files have not been checked again."))
    lines.extend([say(f"任务 {report['task_id']} · 本机记录", f"Task {report['task_id']} · Local records"),
                  say(f"报告生成于 {report['generated_at']}", f"Report generated at {report['generated_at']}"),
                  say(f"最后读取于 {last}。", f"Last read at {last}.")])
    if seq is None:
        lines.append(say("没有从第一条起连续可核对的记录。", "No continuous history could be verified from the first event."))
    else:
        lines.append(say(f"从头连续核对到第 {seq} 条，记录时间 {when}。",
                         f"Verified the history through event #{seq}, recorded at {when}."))
    agents = report["agent_runs"]
    if agents:
        completed = sum(a["process_status"] == "COMPLETED" for a in agents)
        lines.append(say(f"本机保存了 {len(agents)} 次 Agent 调用，其中 {completed} 次命令执行完毕。",
                         f"Local agent calls: {len(agents)}. Commands completed: {completed}."))
    if not report["attempts"] and report["findings"]:
        lines.append(say("没有可列出的验收记录。", "No verification attempts to show."))
    for i, row in enumerate(report["attempts"], 1):
        sent, received = verdict(row["source_verdict"]), verdict(row["received_verdict"])
        counts = row["counts"]
        lines.extend(["", say(f"第 {i} 次检查　验迹判定{sent}，任务系统记录为{received}。",
                              f"Check {i} · Yanji reported {sent}. The task runner recorded {received}.")])
        diagnosis = row.get("includes_diagnosis")
        if diagnosis:
            lines.append(say("这次检查包含原因排查。排查通过不代表程序已经修好。",
                             "This check includes a diagnosis. A successful diagnosis does not confirm a fix."))
        if counts.get("expected") is not None:
            n, p, f, u = (counts[k] for k in ("expected", "passed", "failed", "unknown"))
            if diagnosis:
                lines.append(say(f"共 {n} 项，{p} 项相符，{f} 项不符，{u} 项还无法判断。",
                                 f"Of {n} comparisons, {p} matched, {f} did not match and {u} are unresolved."))
            else:
                lines.append(say(f"共 {n} 项，{p} 项通过，{f} 项未通过，{u} 项还无法判断。",
                                 f"Of {n} checks, {p} passed, {f} failed and {u} are unresolved."))
        if details:
            lines.append(f"  attempts/{row['attempt_id']}/")
    if not report["deliveries"] and (report["findings"] or not report["attempts"]):
        lines.append(say("没有找到交付记录。", "No delivery records found."))
    for i, row in enumerate(report["deliveries"], 1):
        sent, received = verdict(row["source_verdict"]), verdict(row["received_verdict"])
        read = reads.get(row["readback"], say("文件情况未知", "file status unknown"))
        status = {"DELIVERED": say("已导出", "exported"), "ERROR": say("交付报错", "export error"),
                  "INTERRUPTED": say("交付中断", "interrupted"),
                  "BLOCKED": say("交付系统拒绝导出", "export refused")}.get(row["status"], say("结果未知", "unknown"))
        if row["published"] is True and row["status"] != "DELIVERED":
            status += say("，但记录显示文件已导出", ", but the record says files were exported")
        lines.extend(["", say(f"第 {i} 次交付　{status}。{read}。", f"Delivery {i} · {status}. {read}."),
                      say(f"交付前复查　验迹判定{sent}，交付系统收到{received}。",
                          f"Before export, Yanji reported {sent}. Delivery received {received}.")])
        if details:
            lines.extend([f"  deliveries/{row['delivery_id']}/", f"  {row.get('destination') or '—'}"])
    if report["findings"]:
        lines.extend(["", say("需要核实的地方", "What to check")])
        labels = {}
        for group, field, zh, en in (("attempts", "attempt_id", "检查", "Check"),
                                     ("deliveries", "delivery_id", "交付", "Delivery")):
            for i, row in enumerate(report[group], 1):
                if row.get(field):
                    labels[field, row[field]] = say(f"第 {i} 次{zh}：", f"{en} {i} — ")
        for finding in report["findings"]:
            prefix = "".join(labels.get((field, finding.get(field)), "") for field in ("attempt_id", "delivery_id"))
            lines.append("- " + prefix + finding["en" if language == "en" else "zh"])
            if details:
                lines.append(f"  {finding['code']} · {finding['file']}")
        lines.append(say("这些记录无法说明原因。请核对原件，再决定怎么处理。",
                         "The records do not explain why. Check the originals before deciding what to do."))
    lines.extend(["", say("只核对本机记录和你指定的导出目录。无法确认厂商内部操作、谁批准了操作，或同一账户是否改过全部记录。",
                          "This review covers local records and the export folders you selected. It cannot verify "
                          "provider activity, who approved an action, or whether one account rewrote all records."),
                  say(f"查看工具版本 {__version__} · 对账只报告差异，不批准或阻止交付。",
                      f"Viewer version {__version__} · This report cannot approve or block delivery.")])
    if not details:
        lines.append(say("加 --details 查看对应的原始文件位置。", "Use --details to locate the original records."))
    return "\n".join(lines)
