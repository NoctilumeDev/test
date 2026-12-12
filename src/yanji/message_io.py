"""Read messages directly, without a language compiler or a running agent."""
import json
import uuid

from . import exchange


def wrap_review(report):
    return exchange.make("reconciliation", task_id=report["task_id"], object_id=report["task_id"],
                         run_id="review-" + uuid.uuid4().hex, version=None, contract_sha256=None,
                         recorded_at=report["generated_at"], data={"report": report})


def wrap_approval(proposal, authorization):
    return exchange.make("revision_authorization", task_id=proposal["task_id"],
                         object_id=proposal["contract"]["id"], version=None,
                         run_id=proposal["proposal_id"], contract_sha256=proposal["contract_sha256"],
                         data={"authorization": authorization})


def approval_for(message, proposal):
    exchange.validate(message, event="revision_authorization")
    if (message["missing"] or message["version"] is not None
            or message["object_id"] != proposal["contract"]["id"]
            or message["task_id"] != proposal["task_id"] or message["run_id"] != proposal["proposal_id"]
            or message["contract_sha256"] != proposal["contract_sha256"]):
        raise ValueError("Authorization message does not match this revision")
    # The regular revision path still checks the signature, nonce, decisions and expiry.
    return message["data"]["authorization"]


_LABELS = {
    "draft": ("合同草案，尚未确认", "Draft requirements, awaiting confirmation"),
    "requirements": ("检查要求", "Requirements for this run"),
    "assignment": ("交给 Agent 的任务", "Assignment sent to the agent"),
    "confirmation": ("只确认草案，不授予执行或交付权限", "Draft confirmation only. No permission to run or deliver"),
    "revision_authorization": ("修改要求的授权记录，使用时还要核对签名和有效期",
                               "Revision approval. Its signature and validity period must still be checked when used"),
    "agent_reply": ("Agent 自己的回复", "The agent’s own reply"),
    "check_request": ("要求工具做的检查", "Request sent to the checker"),
    "observation": ("工具报告的结果", "What the checker reported"),
    "findings": ("交给验迹的检查记录", "Records submitted for verification"),
    "verdict": ("验迹给出的结果", "Yanji’s verdict"),
    "received": ("交付端收到的结果", "Result received by the exporter"),
    "export": ("导出记录", "Export record"),
    "reconciliation": ("对账报告", "Reconciliation report"),
}


def render(message, language, *, paired=False, details=False):
    en = language == "en"
    def text(zh, english):
        return english if en else zh
    event, data = message["event"], message["data"]
    lines = [_LABELS[event][int(en)], text("任务 ", "Task ") + message["task_id"] +
             text(" · 轮次 ", " · Run ") + message["run_id"], message["recorded_at"]]
    if event in {"requirements", "draft", "assignment"}:
        contract = (data["order"] if event == "assignment" else data)["contract"]
        lines.extend([contract["goal"], contract["scope"], *contract["open_questions"]])
    if event == "reconciliation":
        from .reconciliation_text import render_reconciliation
        lines.append(render_reconciliation(data["report"], language, details, saved=True))
    if event in {"received", "verdict"}:
        lines.append(str(data.get("verdict") or data.get("m_verdict") or text("未知", "Unknown")))
        if event == "verdict":
            for row in data["rule_results"]:
                if row["status"] != "PASS":
                    lines.append(f'{row["id"]} · {row["status"]}')
    if event == "check_request":
        lines.append(text("检查项目 ", "Requested check ") + data["check_id"])
    if event in {"observation", "findings"}:
        item = data["observation"] if event == "findings" else data
        lines.append(text("检查已结束。", "The check finished.") if item["execution_complete"] else
                     text("没有完整的检查结果。", "The check result is incomplete."))
        for k, value in item["facts"].items():
            if item["fact_validity"].get(k) is not True:
                lines.append(k + text(" 未确认", " unconfirmed"))
            elif type(value) in (bool, int, float, str):
                lines.append(k + " = " + json.dumps(value, ensure_ascii=False))
    if event == "agent_reply":
        lines.extend([data["action"], *data.get("questions", [])])
        if "reason" in data:
            lines.append(data["reason"])
    if event == "export":
        lines.append(text("已导出", "Exported") if data["published"] else text("未导出", "Not exported"))
        lines.extend([data["status"], data["destination"]])
    if message["missing"]:
        lines.append(text("缺少 ", "Missing ") + ", ".join(message["missing"]))
    if message["reply_to"]:
        lines.append(text("已和原请求核对。", "Matches the supplied request.") if paired else
                     text("未核对原请求。", "Original request not checked."))
    lines.append(text("消息格式和摘要相符。还没核实发送者和原件。", "Format and digest checked. Sender and original files unverified."))
    if details:
        lines.append(json.dumps(message, ensure_ascii=False, indent=2))
    return "\n".join(lines)
