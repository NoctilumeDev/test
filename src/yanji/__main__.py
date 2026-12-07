"""Machine-readable CLI; commands do not silently convert unfinished to success."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(prog="yanji", description="Contract, evidence, repair and exact-artifact delivery")
    result.add_argument("--version", action="version", version=__version__)
    result.add_argument("--store", type=Path, default=Path(".yanji"), help="Trusted task store, separate from candidate workspace")
    commands = result.add_subparsers(dest="command", required=True)
    for name in ("init", "verify", "status", "work-order", "propose-revision", "revise", "answer", "run", "deliver"):
        p = commands.add_parser(name)
        p.add_argument("--task", required=True)
        if name in {"init", "propose-revision"}:
            p.add_argument("--contract", type=Path, required=True)
        if name == "init":
            p.add_argument("--workspace", type=Path, required=True)
            p.add_argument("--revision-key", type=Path, help="External operator key; absent means revisions are disabled")
        if name == "propose-revision":
            p.add_argument("--ttl-seconds", type=int, default=3600)
            p.add_argument("--output", type=Path, required=True, help="Write the exact proposal for operator review")
        if name == "revise":
            p.add_argument("--proposal-id", required=True)
            p.add_argument("--authorization", type=Path, required=True)
            p.add_argument("--key", type=Path, required=True, help="Host verification copy of the enrolled external operator key")
        if name == "answer":
            p.add_argument("--text", required=True)
        if name == "run":
            p.add_argument("--agent", type=Path, required=True, help="JSON argv and timeout_seconds specification")
            p.add_argument("--max-attempts", type=int, default=3)
        if name == "deliver":
            p.add_argument("--output", type=Path, required=True)
    p = commands.add_parser("operator-keygen", help="Create an external operator key; never place it in a candidate or task store")
    p.add_argument("--output", type=Path, required=True)
    p = commands.add_parser("authorize-revision", help="Sign exact per-change decisions; run by the designated operator")
    p.add_argument("--proposal", type=Path, required=True)
    p.add_argument("--decisions", type=Path, required=True, help="JSON list of explicit change_id/action decisions")
    p.add_argument("--key", type=Path, required=True)
    p.add_argument("--ttl-seconds", type=int, default=900)
    p.add_argument("--output", type=Path, required=True)
    p = commands.add_parser("sample", help="Write a packaged bounded domain example")
    p.add_argument("--domain", choices=["ledger", "distributed", "compiler", "operating_system"], default="ledger")
    p.add_argument("--output", type=Path, required=True)
    p = commands.add_parser("demo", help="Run a labeled scripted repair with real verification and export")
    p.add_argument("--output", type=Path, required=True)
    for name in ("method-sample", "method-demo"):
        p = commands.add_parser(name, help="Real bounded SQLite diagnosis with executable experiment controls")
        p.add_argument("--output", type=Path, required=True)
    return result


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        from .store import read_json, write_json
        from .workflow import Product
        name = args.command
        if name not in {"operator-keygen", "authorize-revision", "sample", "demo", "method-sample", "method-demo"}:
            product = Product(args.store)
        if name == "init":
            value = product.create(args.task, read_json(args.contract), args.workspace, revision_key=args.revision_key)
        elif name == "propose-revision":
            value = product.propose_revision(args.task, read_json(args.contract), ttl_seconds=args.ttl_seconds)
            write_json(args.output, value)
        elif name == "operator-keygen":
            from .revision import create_operator_key
            value = create_operator_key(args.output)
        elif name == "authorize-revision":
            from .revision import authorize
            # Decisions are a JSON array, whereas read_json deliberately only
            # admits objects for the other protocol files.
            decisions = json.loads(args.decisions.read_text(encoding="utf-8"))
            value = authorize(read_json(args.proposal), args.key, decisions, ttl_seconds=args.ttl_seconds)
            write_json(args.output, value)
        elif name == "revise":
            value = product.revise(args.task, args.proposal_id, read_json(args.authorization), args.key)
        elif name == "verify":
            value = product.verify(args.task)
        elif name == "status":
            value = product.status(args.task)
        elif name == "work-order":
            value = product.work_order(args.task)
        elif name == "answer":
            value = product.answer(args.task, args.text)
        elif name == "run":
            value = product.run_agent(args.task, read_json(args.agent), args.max_attempts)
        elif name == "deliver":
            value = product.deliver(args.task, args.output)
        elif name in {"method-sample", "method-demo"}:
            from .method_examples import sample, demo
            value = sample(args.output) if name == "method-sample" else demo(args.output)
        else:
            from .examples import sample, demo
            value = sample(args.domain, args.output) if name == "sample" else demo(args.output)
        print(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2))
        if value.get("aborted") or value.get("stop_reason") == "ABORTED":
            return 130
        if name in {"verify", "run"} and not value.get("delivery_eligible", False):
            return 2
        return 0
    except KeyboardInterrupt:
        print(json.dumps({"error": "ABORTED", "delivery_eligible": False}))
        return 130
    except Exception as exc:
        print(json.dumps({"error": type(exc).__name__, "detail": str(exc), "delivery_eligible": False}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
