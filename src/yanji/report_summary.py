"""Summaries of saved checks. These functions do not evaluate acceptance rules."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import re

from .report_evidence import RecordMismatch, load_attempt


def _dict(obj):
    return obj if isinstance(obj, dict) else {}


def is_observation(row):
    return _dict(row.get("rule_result", row)).get("severity") == "OBSERVATION"


def headline(verdict, diagnosis, zh):
    kind = ("原因排查" if diagnosis else "验收") if zh else ("Diagnosis" if diagnosis else "Acceptance checks")
    if verdict == "PASS":
        return f"{kind}通过（PASS）" if zh else f"{kind} passed (PASS)."
    if verdict == "FAIL":
        return f"{kind}未通过（FAIL）" if zh else f"{kind} failed (FAIL)."
    if verdict == "PENDING":
        return (f"{kind}（PENDING）。证据不够，暂时不能确认是否通过。" if zh
                else f"{kind} pending (PENDING). We don't have enough evidence yet.")
    if verdict == "INCONCLUSIVE":
        return (f"{kind}无法可靠判断（INCONCLUSIVE）。记录或检查规则有问题。" if zh
                else f"{kind} inconclusive (INCONCLUSIVE). Check the records and rules for errors.")
    return None


def check_counts(rows, coverage, zh):
    """Preserve the registered count even when only part of the ledger is available."""
    expected = _dict(coverage).get("expected")
    if not rows and type(expected) is not int:
        return
    counted = Counter(row.get("status") for row in rows)
    passed, failed = counted["PASS"], counted["FAIL"]
    unknown = len(rows) - passed - failed
    observations = [r for r in rows if is_observation(r) and r.get("status") == "FAIL"]
    enrolled = _dict(coverage).get("denominator")
    if type(expected) is int:
        if expected > len(rows):
            gap = expected - len(rows)
            yield (f"原定 {expected} 项，只能看到 {len(rows)} 条记录，少了 {gap} 条。缺少记录的检查无法确认。"
                   if zh else f"Only {len(rows)} of {expected} planned checks have records. We can't confirm the {gap} missing results.")
        elif expected < len(rows):
            yield (f"原定 {expected} 项，却有 {len(rows)} 条逐项记录，请核对清单。"
                   if zh else f"There are {len(rows)} results for {expected} planned checks. Check the list.")
        elif isinstance(enrolled, list) and Counter(enrolled) != Counter(row.get("id") for row in rows):
            yield ("实际检查的项目和约定的清单对不上。" if zh
                   else "The recorded checks do not match the agreed list.")
    if not rows:
        return
    complete = type(expected) is int and expected == len(rows)
    prefix = ("原定" if complete else "记录中有") if zh else ("Planned checks" if complete else "Recorded checks")
    if observations:
        yield (f"{prefix} {len(rows)} 项，{passed} 项相符，{failed} 项不符，{unknown} 项尚未判断。" if zh else
               f"{prefix} ({len(rows)}) — {passed} matched, {failed} did not match, {unknown} unresolved.")
        if all(_dict(r.get("method")).get("hypothesis") for r in observations):
            count = len(observations)
            noun = "prediction" if count == 1 else "predictions"
            yield (f"其中 {count} 项是预测和实测结果不符。这些预测用来比较不同解释，不单独决定验收结果。"
                   if zh else f"{count} {noun} did not match the data. Predictions help compare explanations and do not decide acceptance on their own.")
        else:
            yield (f"其中 {len(observations)} 项只供观察，不单独决定验收结果。" if zh else
                   f"Observations that differed from expectations: {len(observations)}. These alone do not decide acceptance.")
        hard = sum(r.get("status") == "FAIL" and _dict(r.get("rule_result", r)).get("severity") == "HARD" for r in rows)
        if hard:
            yield (f"另有 {hard} 项必须满足的要求未通过。" if zh else
                   f"{hard} required checks also failed." if hard > 1 else "One required check also failed.")
    else:
        yield (f"{prefix} {len(rows)} 项，{passed} 项通过，{failed} 项未通过，{unknown} 项尚未判断。" if zh else
               f"{prefix} ({len(rows)}) — {passed} passed, {failed} failed, {unknown} unresolved.")
    if counted["ERROR"]:
        n = counted["ERROR"]
        yield (f"尚未判断的项目中有 {n} 项检查出错。" if zh else f"Checks left unresolved by errors: {n}.")


def _row_matches(row, path):
    """Only summarize an exact, evaluated transfer requirement from the sample."""
    rule = _dict(row.get("rule_result"))
    left, right = _dict(rule.get("left")), _dict(rule.get("right"))
    return (rule.get("operator") == "eq" and rule.get("severity") == "HARD"
            and left.get("resolved") is True and left.get("requirement_id") == "check-domain"
            and left.get("path") == path and left.get("value") is (row.get("status") == "PASS")
            and right.get("kind") == "LITERAL" and right.get("value") is True
            and row.get("status") in {"PASS", "FAIL"})


def transfer_results(bound, rows, zh):
    """Use both the recorded result and the original snapshots, never a flag alone."""
    highlights = {}
    for m in bound.transfers:
        amount, count = m.amount, len(m.entries)
        if m.scenario == "concurrent" and bound.overlap_observed:
            for row in rows:
                if not _row_matches(row, "/facts/concurrent_idempotent"):
                    continue
                if (row["status"] == "FAIL" and count > 1 and m.entries == (amount,) * count
                        and m.debit == m.credit == count * amount):
                    highlights[row["id"]] = (
                        f"同一笔转账被重复扣款。应转 {amount}，实际转了 {m.debit}，数据库里有 {count} 条流水。" if zh else
                        f"The payer was charged {m.debit} instead of {amount} for a single transfer. The database shows {count} entries.")
                elif (row["status"] == "PASS" and m.entries == (amount,) and m.debit == m.credit == amount):
                    highlights[row["id"]] = (
                        f"同一笔转账重复提交，只扣了 {amount}，收款方收到 {amount}，留下 1 条流水。" if zh else
                        f"The same transfer was submitted twice. The payer paid {amount}, the recipient received {amount}, and the database recorded one entry.")
        elif m.scenario == "rollback" and bound.rollback_observed:
            for row in rows:
                if not _row_matches(row, "/facts/rollback_atomic"):
                    continue
                if row["status"] == "FAIL" and m.debit > 0 and m.credit == 0:
                    highlights[row["id"]] = (
                        f"收款失败后，扣款没有全额退回。付款方少了 {m.debit}，收款方没有收到钱。" if zh else
                        f"The recipient got nothing, but the payer was still short {m.debit} after the transfer failed.")
                elif row["status"] == "PASS" and m.before == m.after and count == 0:
                    highlights[row["id"]] = (
                        "收款失败后，双方余额和转账前一样，没有留下转账流水。" if zh else
                        "After the failed transfer, both balances matched their starting values. No transfer entry remained.")
    return highlights


def readings(bound, zh, details):
    for m in bound.transfers:
        if not details and m.scenario not in ("concurrent", "rollback"):
            continue
        label = {
            "concurrent": ("重复提交", "Duplicate request"),
            "rollback": ("收款故障测试", "Credit failure test"),
            "normal": ("正常转账", "Normal transfer"),
            "lost_ack": ("丢失确认后重试", "Retry after a lost response"),
        }[m.scenario][not zh]
        count = len(m.entries)
        yield (f"- {label}。付款方 {m.before[0]} → {m.after[0]}，收款方 {m.before[1]} → {m.after[1]}，{count} 条流水。"
               if zh else f"- {label}. Payer {m.before[0]} → {m.after[0]}, recipient {m.before[1]} → {m.after[1]}, "
               + ("1 entry." if count == 1 else f"{count} entries."))
        if details:
            yield f"  {m.business_id}  ·  {m.path}"
    for trial in bound.trials:
        first, baseline = trial.name.startswith("first"), trial.name.endswith("baseline")
        if zh:
            place = ("第一轮" if first else "第二轮") + ("对照组" if baseline else "实验组")
            entries = "入账条数未记录" if trial.entries is None else f"入账 {trial.entries} 次"
            yield f"- {place}。请求送达 {trial.deliveries} 次，余额 {trial.balance}，{entries}。"
        else:
            place = ("Round 1" if first else "Round 2") + (" baseline" if baseline else " test")
            entries = ("entry count unavailable" if trial.entries is None else
                       "1 entry" if trial.entries == 1 else f"{trial.entries} entries")
            times = "once" if trial.deliveries == 1 else f"{trial.deliveries} times"
            yield f"- {place}. Request delivered {times}, balance {trial.balance}, {entries}."
        if details:
            yield f"  {trial.path}"


def report_identity(value, context, bound, zh):
    """Show missing fields as unknown. Never present request time as the observation time."""
    request = bound.request if bound else _dict(value.get("request"))
    plan = _dict(value.get("plan"))
    specs = plan.get("observation_specs") or []

    def common(section, field):
        values = [_dict(_dict(s).get(section)).get(field) for s in specs]
        if values and all(item == values[0] for item in values):
            return values[0]

    missing = "未记录" if zh else "not recorded"
    subject = _dict(value.get("subject"))
    task = request.get("task_id") or value.get("task_id") or common("coordinates", "task_id") or missing
    attempt = request.get("attempt_id") or value.get("attempt_id") or common("coordinates", "attempt_id") or missing
    digest = (request.get("candidate_sha256") or value.get("candidate_sha256") or
              common("coordinates", "candidate_sha256") or _dict(value.get("candidate")).get("sha256") or
              subject.get("version") or missing)
    version = _dict(context).get("version") or common("contract", "version") or missing
    if isinstance(digest, str) and re.fullmatch("[a-f0-9]{64}", digest):
        digest = digest[:12] + "…"
    yield (f"任务 {task}  ·  检查轮次 {attempt}" if zh else f"Task {task}  ·  Attempt {attempt}")
    yield (f"程序版本 {digest}  ·  要求版本 {version}" if zh else f"Program {digest}  ·  Requirements version {version}")
    timestamp = (bound.reported_at if bound else value.get("created_at") if value.get("report_kind") else None)
    yield (f"原验收报告生成时间  {timestamp or missing}" if zh else f"Original report created  {timestamp or missing}")
    if request.get("created_at"):
        yield (f"检查请求时间  {request['created_at']}" if zh else f"Check requested  {request['created_at']}")


def demo_attempt(root, value):
    """Use only an explicitly requested demo folder and its own saved task."""
    request = _dict(value.get("request"))
    task, attempt = request.get("task_id"), request.get("attempt_id")
    if not (isinstance(task, str) and re.fullmatch("[a-z][a-z-]*", task)
            and isinstance(attempt, str) and re.fullmatch("attempt-[0-9]+-[0-9a-f]+", attempt)):
        raise RecordMismatch("request.json")
    return load_attempt(Path(root) / "host" / task / "attempts" / attempt, live=value)
