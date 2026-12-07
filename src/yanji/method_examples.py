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
        "goal": "Establish a bounded explanation of repeated credit under duplicate delivery",
        "scope": "Two repetitions, one SQLite candidate, amount 7; compare the two registered hypotheses only",
        "assumptions": ["Selected observer and SQLite readback are trusted"],
        "exclusions": ["All possible causes", "Other schedules and workloads", "Repairing this intentionally broken candidate"],
        "controls": ["Compare one request with duplicate delivery; explicit executable controls are under experiments"],
        "open_questions": [], "artifact": {"entrypoint": "candidate.py"},
        "checks": [{"id": "sqlite", "adapter": {"kind": "command", "pack": str(output / "observer"),
                    "argv": ["{python}", "-I", "{pack}/probe.py", "{candidate}", "{output}", "{request}", mode],
                    "timeout_seconds": 60}}],
        "obligations": [
            {"id": "ledger-consistency", "kind": "invariant", "statement": "Observed balance equals actual receipt rows",
             "left": {"check": "sqlite", "path": "/facts/second_intervention/outcome/ledger_matches_rows"},
             "operator": "eq", "right": True},
            {"id": "all-runs", "kind": "closure", "statement": "All four pre-registered executions were observed",
             "left": operand("run_count"), "operator": "eq", "right": 4}],
        "experiments": [{"id": "replay", "scope": "Duplicate receipt replay with fixed ledger input and environment",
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
        "diagnoses": [{"id": "double-credit", "scope": "Replay reproduces double credit with two correlated receipt rows in this candidate",
            "experiments": ["replay"], "hypotheses": [
                {"id": "duplicate", "statement": "This candidate credits each delivery of the same request again",
                 "predictions": predicates("dup", 14), "positive_evidence": predicates("dup-mechanism", 14, True)},
                {"id": "idempotent", "statement": "This candidate credits the same request only once",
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
              "note": "Normal PASS qualifies the bounded diagnosis contract, not software correctness or a repair."}
    write_json(output / "summary.json", result)
    return result
