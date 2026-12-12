"""Machine-readable CLI; commands do not silently convert unfinished to success."""
from __future__ import annotations

import argparse
from functools import partial
import json
import re
import sys
from pathlib import Path

from . import __version__
from .human import (HumanArgumentParser, add_display_arguments, choose, render_error,
                    render_attempt, render_file, render_report, requested_language)
from .records import describe, dumps


def parser(language="zh") -> argparse.ArgumentParser:
    t = lambda zh, en: choose((zh, en), language)
    result = HumanArgumentParser(prog="yanji", language=language,
        description=t("按约定要求检查程序、保留结果并导出通过检查的文件。默认输出 JSON；加 --human 看普通语言说明。",
                      "Check a program against agreed requirements, retain results, and export checked files. Output is JSON by default; use --human for a readable report."))
    result.add_argument("--version", action="version", version=__version__, help=t("显示版本并退出", "show version and exit"))
    result.add_argument("--store", type=Path, default=Path(".yanji"), help=t("保存任务记录的目录，须与待检查程序分开", "task record directory, separate from the candidate workspace"))
    add_display_arguments(result, language=language)
    commands = result.add_subparsers(dest="command", required=True, parser_class=partial(HumanArgumentParser, language=language))
    descriptions = {
        "init": ("登记任务要求与工作目录", "register task requirements and a workspace"),
        "verify": ("运行检查并保存结果", "run checks and retain the results"),
        "status": ("检查上次的结果是否仍适用于当前文件", "check whether saved results still apply to the workspace"),
        "work-order": ("查看任务要求和最近反馈", "show task requirements and latest feedback"),
        "propose-revision": ("提出具体的任务要求修改，供人审查", "propose exact requirement changes for review"),
        "revise": ("应用已获授权的修改建议", "apply an authorized revision proposal"),
        "answer": ("保存你对未解决问题的回答", "record answers to open questions"),
        "run": ("运行配置好的助手，按限定次数修改并检查", "run the configured agent for a bounded repair-and-check loop"),
        "deliver": ("重新核对后将文件导出到新目录", "recheck and export the artifact to a new directory"),
    }
    def command(name, description):
        p = commands.add_parser(name, help=description, description=description)
        add_display_arguments(p, subcommand=True, language=language, readable_default=name == "explain")
        return p
    for name in ("init", "verify", "status", "work-order", "propose-revision", "revise", "answer", "run", "deliver"):
        p = command(name, choose(descriptions[name], language))
        p.add_argument("--task", required=True, help=t("任务编号", "task identifier"))
        if name in {"init", "propose-revision"}:
            p.add_argument("--contract", type=Path, required=True, help=t("任务要求 JSON 文件", "task requirements JSON file"))
        if name == "init":
            p.add_argument("--workspace", type=Path, required=True, help=t("待检查程序所在目录", "candidate program directory"))
            p.add_argument("--revision-key", type=Path, help=t("操作者在外部保管的密钥；不提供则不允许修改要求", "operator key kept outside the task; omit to disable revisions"))
        if name == "propose-revision":
            p.add_argument("--ttl-seconds", type=int, default=3600, help=t("修改建议有效期，单位秒", "proposal lifetime in seconds"))
            p.add_argument("--output", type=Path, required=True, help=t("保存具体修改建议的文件", "file for the exact revision proposal"))
        if name == "revise":
            p.add_argument("--proposal-id", required=True, help=t("修改建议编号", "revision proposal identifier"))
            p.add_argument("--authorization", type=Path, required=True, help=t("操作者已签署的授权文件", "signed operator authorization file"))
            p.add_argument("--key", type=Path, required=True, help=t("用于核验授权的已登记操作者密钥", "enrolled operator key used to verify authorization"))
        if name == "answer":
            p.add_argument("--text", required=True, help=t("回答内容", "answer text"))
        if name == "run":
            p.add_argument("--agent", type=Path, required=True, help=t("助手命令配置 JSON，含 argv 和 timeout_seconds", "agent command JSON with argv and timeout_seconds"))
            p.add_argument("--max-attempts", type=int, default=3, help=t("本次最多尝试次数", "maximum attempts for this run"))
        if name == "deliver":
            p.add_argument("--output", type=Path, required=True, help=t("新的导出目录；不会覆盖已有目录", "new export directory; existing directories are not overwritten"))
    p = command("operator-keygen", t("创建操作者密钥，请保存在程序和任务目录之外", "create an operator key outside the candidate and task directories"))
    p.add_argument("--output", type=Path, required=True, help=t("新密钥文件位置", "new key file location"))
    p = command("authorize-revision", t("由操作者逐项签署修改决定", "sign explicit change decisions as the operator"))
    p.add_argument("--proposal", type=Path, required=True, help=t("具体修改建议文件", "exact revision proposal file"))
    p.add_argument("--decisions", type=Path, required=True, help=t("逐项决定 JSON 列表，含 change_id 和 action", "JSON list of change_id and action decisions"))
    p.add_argument("--key", type=Path, required=True, help=t("操作者密钥文件", "operator key file"))
    p.add_argument("--ttl-seconds", type=int, default=900, help=t("授权有效期，单位秒", "authorization lifetime in seconds"))
    p.add_argument("--output", type=Path, required=True, help=t("保存授权的文件", "authorization output file"))
    p.add_argument("--message", action="store_true", help=t("用公共消息保存签名授权", "save the signed approval as a message"))
    p = command("sample", t("复制一个有明确范围的示例", "copy a bounded example"))
    p.add_argument("--domain", choices=["ledger", "distributed", "compiler", "operating_system"], default="ledger", help=t("示例：转账、分布式、编译器或操作系统", "example: ledger, distributed system, compiler, or operating system"))
    p.add_argument("--output", type=Path, required=True, help=t("新的示例目录", "new example directory"))
    p = command("demo", t("运行脚本模拟修复示例，实际检查并导出；不是模型能力评测", "run a scripted repair demo with real checks and export; not an AI capability evaluation"))
    p.add_argument("--output", type=Path, required=True, help=t("新的演示目录", "new demo directory"))
    for name in ("method-sample", "method-demo"):
        p = command(name, t("准备原因排查示例；不修复程序" if name == "method-sample" else "运行有明确范围的 SQLite 原因排查；不修复程序", "prepare a bounded diagnosis example; no repair" if name == "method-sample" else "run a bounded SQLite diagnosis; no repair"))
        p.add_argument("--output", type=Path, required=True, help=t("新的示例目录", "new example directory"))
    p = command("reconcile", t("只读核对历次验收和交付，列出差异与缺失", "compare checks with delivery records without authorizing or changing anything"))
    p.add_argument("--message", action="store_true", help=t("按公共消息格式输出报告", "output the report as a message"))
    p.add_argument("--task", required=True, help=t("任务编号", "task identifier"))
    p.add_argument("--delivery", type=Path, action="append", default=[], help=t("直接核对这个导出目录。多个目录可重复指定", "read back this exported directory. Repeat for multiple deliveries"))
    p = command("message", t("核对一条公共消息的格式、摘要和对应的请求", "check a message, its digest and optionally its request"))
    p.add_argument("--input", type=Path, required=True, help=t("要核对的消息", "message to check"))
    p.add_argument("--parent", type=Path, help=t("回复对应的原请求", "original request for this reply"))
    p = command("records", t("查看 JSON 阅读副本和字段说明", "show a JSON record with field descriptions and the original values"))
    p.add_argument("--input", type=Path, required=True, help=t("要查看的 JSON 文件", "JSON file to inspect"))
    p = command("explain", t("查看一轮检查或单个 JSON 文件，不重跑实验", "explain a saved attempt or a single file without rerunning the experiment"))
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--input", type=Path, help=t("已有结果、任务要求或收据 JSON 文件", "existing result, requirements, or receipt JSON file"))
    group.add_argument("--attempt", type=Path, help=t("完整检查目录，包含本轮要求、收据和原始记录", "attempt directory with its requirements, receipt and original records"))
    p.add_argument("--contract", type=Path, help=t("可选。只有与本次检查用的是同一份要求，才会用它解释结果", "optional requirements file, used only if its identity matches the result"))
    return result


def _emit(value, args, product=None):
    if not args.human and args.command != "explain":
        print(dumps(value))
        return
    contract = None
    if product is not None:
        try:
            contract = product.store.current_contract(args.task)
        except Exception:
            # Missing context is displayed as missing; presentation cannot change the command result.
            pass
    try:
        bound = None
        request = value.get("request") or {}
        attempt_id = request.get("attempt_id")
        if (product is not None and args.command in {"verify", "status", "run"} and
                request.get("task_id") == args.task and isinstance(attempt_id, str) and
                re.fullmatch(r"attempt-[0-9]{4,}-[0-9a-f]{8}", attempt_id)):
            from .report_evidence import load_attempt
            try:
                bound = load_attempt(product.store.task_dir(args.task) / "attempts" / attempt_id, live=value)
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
                print(choose(("记录缺失或对不上。以下是宿主给出的结果，请核对原件。",
                              "Records are missing or disagree. Check the originals before relying on this host result."), args.lang))
                print(str(exc))
        demo = args.output if args.command in {"demo", "method-demo"} else None
        print(render_report(value, contract=contract, language=args.lang, details=args.details,
                            operation=args.command, bound=bound, demo_root=demo))
    except Exception as exc:
        print(choose(("无法生成报告。下面是原始结果。", "The readable view could not be produced. The original result follows."), args.lang))
        print(choose(("技术详情：", "Technical details: "), args.lang) + str(exc))
        print(dumps(value))


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    args = parser(requested_language(argv)).parse_args(argv)
    try:
        if args.command == "message":
            from . import exchange, message_io
            parent = exchange.load(args.parent) if args.parent else None
            message = exchange.load(args.input, parent=parent)
            print(message_io.render(message, args.lang, paired=bool(parent), details=args.details)
                  if args.human else json.dumps(message, ensure_ascii=False, indent=2))
            return 0
        if args.command == "records":
            from .reconcile import load_record
            print(dumps(describe(load_record(args.input), language=args.lang, source=str(args.input))))
            return 0
        if args.command == "reconcile":
            from .reconcile import reconcile, render_reconciliation
            report = reconcile(args.store, args.task, args.delivery)
            if args.message:
                from .message_io import wrap_review
                if args.human:
                    raise ValueError("Choose --message or --human")
                print(json.dumps(wrap_review(report), ensure_ascii=False, indent=2))
                return 0
            print(render_reconciliation(report, args.lang, args.details) if args.human else dumps(report))
            # Successful reporting is never an approval to deliver.
            return 0
        if args.command == "explain":
            if args.attempt is not None:
                if args.contract:
                    raise ValueError(choose(("完整目录自带合同，请去掉 --contract。", "The attempt already contains its contract. Omit --contract."), args.lang))
                print(render_attempt(args.attempt, language=args.lang, details=args.details))
                return 0
            print(render_file(args.input, contract_path=args.contract, language=args.lang, details=args.details))
            return 0
        from .store import read_json, write_json
        from .workflow import Product
        name = args.command
        product = None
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
            from .reconcile import load_record
            proposal = load_record(args.proposal)
            value = authorize(proposal, args.key, load_record(args.decisions), ttl_seconds=args.ttl_seconds)
            if args.message:
                from . import exchange, message_io
                value = message_io.wrap_approval(proposal, value)
                exchange.save(args.output, value)
                print(message_io.render(value, args.lang, details=args.details) if args.human else dumps(value))
                return 0
            write_json(args.output, value)
        elif name == "revise":
            from .reconcile import load_record
            from . import exchange, message_io, revision
            approval = load_record(args.authorization)
            if isinstance(approval, dict) and approval.get("schema_version") == exchange.PROTOCOL:
                folder = revision.proposal_directory(product.store, args.task, args.proposal_id)
                approval = message_io.approval_for(approval, load_record(folder / "proposal.json"))
            value = product.revise(args.task, args.proposal_id, approval, args.key)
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
        _emit(value, args, product)
        if value.get("aborted") or value.get("stop_reason") == "ABORTED":
            return 130
        if name in {"verify", "run"} and not value.get("delivery_eligible", False):
            return 2
        return 0
    except KeyboardInterrupt:
        value = {"error": "ABORTED"}
        if args.command not in {"records", "reconcile", "message"}:
            value["delivery_eligible"] = False
        print(render_error(value, language=args.lang) if args.human or args.command == "explain" else dumps(value))
        return 130
    except Exception as exc:
        value = {"error": type(exc).__name__, "detail": str(exc)}
        if args.command not in {"records", "reconcile", "message"}:
            value["delivery_eligible"] = False
        print(render_error(value, language=args.lang) if args.human or args.command == "explain" else dumps(value))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
