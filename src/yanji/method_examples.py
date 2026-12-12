"""Installed real experiments for method controls; this is a diagnosis, not a repair."""
from __future__ import annotations

import hashlib
from pathlib import Path
import platform
import shutil
import sqlite3


def sample(output: Path, mode: str = "normal") -> dict:
    from .store import write_json
    source = Path(__file__).parent / "data" / "controlled"
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    shutil.copytree(source / "candidate", output / "workspace")
    shutil.copytree(source / "observer", output / "observer")
    operand = lambda name: {"check": "sqlite", "path": "/facts/" + name}
    trials = [{"id": name, "baseline": operand(name + "_baseline"),
               "intervention": operand(name + "_intervention")} for name in ("first", "second")]
    def predicates(prefix: str, replay_balance: int, mechanism: bool = False) -> list[dict]:
        return [{"id": f"{prefix}-{trial}-{arm}", "experiment": "replay", "trial": trial, "arm": arm,
                 "path": "/mechanism/same_request_rows" if mechanism else "/outcome/balance",
                 "expected": (1 if arm == "baseline" else replay_balance // 7) if mechanism
                             else (7 if arm == "baseline" else replay_balance)}
                for trial in ("first", "second") for arm in ("baseline", "intervention")]
    contract = {
        "schema_version": 2, "id": "replay-diagnosis", "version": 1,
        "goal": "检查同一收款请求被重复送达时，为什么会重复入账；结论只限于本次实验。",
        "scope": "同一个 SQLite 程序重复做两轮实验，每次金额为 7；只比较事先列出的两种解释。",
        "assumptions": ["本实验依赖指定检查工具可靠，并能正确直接读取 SQLite 数据库。"],
        "exclusions": ["不排除所有其他原因", "不检查其他执行顺序和工作负载", "不修复这个故意有缺陷的程序"],
        "controls": ["比较同一请求送达一次和送达两次的结果；要固定哪些条件，具体列在 experiments 中。"],
        "open_questions": [], "artifact": {"entrypoint": "candidate.py"},
        "checks": [{"id": "sqlite", "adapter": {"kind": "command", "pack": str(output / "observer"),
                    "argv": ["{python}", "-I", "{pack}/probe.py", "{candidate}", "{output}", "{request}", mode],
                    "timeout_seconds": 60}}],
        "obligations": [
            {"id": "ledger-consistency", "kind": "invariant", "statement": "第二轮重复通知后，读到的余额必须与数据库中的实际入账记录相符。",
             "left": {"check": "sqlite", "path": "/facts/second_intervention/outcome/ledger_matches_rows"},
             "operator": "eq", "right": True},
            {"id": "all-runs", "kind": "closure", "statement": "事先安排的四次运行都必须有实际观察记录。",
             "left": operand("run_count"), "operator": "eq", "right": 4}],
        "experiments": [{"id": "replay", "scope": "固定账目输入和运行环境，只比较收款请求送达一次与重复送达的结果。",
            "binding": {"candidate": "/candidate_sha256", "attempt": "/attempt_id"},
            "fixed": [{"id": "amount", "path": "/input/amount", "expected": 7},
                      {"id": "currency", "path": "/input/currency", "expected": "CNY"},
                      {"id": "initial", "path": "/input/initial_balance", "expected": 0}],
            "environment": [
                {"id": "tools", "path": "/tools_sha256", "expected": {"request": "tools_sha256"}},
                {"id": "python", "path": "/environment/python", "expected": platform.python_version()},
                {"id": "sqlite", "path": "/environment/sqlite", "expected": sqlite3.sqlite_version},
                {"id": "source", "path": "/environment/candidate_file_sha256",
                 "expected": hashlib.sha256((output / "workspace" / "candidate.py").read_bytes()).hexdigest()}],
            "intervention": {"id": "repeat-count", "path": "/input/replays", "before": 1, "after": 2},
            "preconditions": [{"id": "executed", "path": "/runtime/exit_code", "expected": 0}],
            "repetitions": 2, "trials": trials, "order": None}],
        "diagnoses": [{"id": "double-credit", "scope": "只检查这个程序：同一请求重复送达后，是否重复入账并留下对应的两条入账记录。",
            "experiments": ["replay"], "hypotheses": [
                {"id": "duplicate", "statement": "这个程序每收到一次相同请求，就会再入账一次。",
                 "predictions": predicates("dup", 14), "positive_evidence": predicates("dup-mechanism", 14, True)},
                {"id": "idempotent", "statement": "这个程序对同一请求只入账一次。",
                 "predictions": predicates("once", 7), "positive_evidence": predicates("once-mechanism", 7, True)}]}],
        "claims": [{"id": "replay-explanation", "diagnosis": "double-credit", "hypothesis": "duplicate",
                    "refutations": [{"hypothesis": "idempotent", "prediction": "once-first-intervention"}]}],
    }
    write_json(output / "contract.json", contract)
    return {"root": str(output), "contract": str(output / "contract.json"),
            "workspace": str(output / "workspace"), "mode": mode,
            "scope": contract["scope"], "task_kind": "bounded-diagnosis-of-intentionally-broken-program"}


def demo(output: Path) -> dict:
    from .store import read_json, write_json
    from .workflow import Product
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    results = {}
    for mode in ("normal", "confounded", "no-stimulus", "omit-trial", "missing-mechanism", "stale-attempt"):
        example = sample(output / mode, mode)
        product = Product(output / "host")
        product.create(mode, read_json(Path(example["contract"])), Path(example["workspace"]))
        result = product.verify(mode)
        if result["delivery_eligible"] != (mode == "normal"):
            raise RuntimeError(f"Unexpected experimental qualification for {mode}: {result}")
        results[mode] = result
    result = {"kind": "real-sqlite-controlled-diagnosis-and-counterexamples", "results": results,
              "note": "正常案例的 PASS 只表示本次故障解释符合约定；不表示软件整体正确，也不表示已经修复。"}
    write_json(output / "summary.json", result)
    return result
