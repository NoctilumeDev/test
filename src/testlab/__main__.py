from __future__ import annotations

import argparse
from functools import partial
from yanji.records import dumps
import sys
from pathlib import Path

from testlab.harness import check, run
from yanji.human import (HumanArgumentParser, add_display_arguments, choose,
                         render_error, render_report, requested_language)


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    language = requested_language(argv)
    t = lambda zh, en: choose((zh, en), language)
    parser = HumanArgumentParser(prog="testlab", language=language, description=t("按要求运行实验。默认输出 JSON，加 --human 查看报告。", "Run bounded experiments against selected requirements. Output is JSON by default; use --human for a readable result."))
    add_display_arguments(parser, language=language)
    sub = parser.add_subparsers(dest="command", required=True, parser_class=partial(HumanArgumentParser, language=language))
    for name in ("run", "check"):
        cmd = sub.add_parser(name, help=t("运行实验" if name == "run" else "核对已保存的实验记录", "run experiments" if name == "run" else "check retained experiment records"))
        add_display_arguments(cmd, subcommand=True, language=language)
        cmd.add_argument("--candidate", type=Path, required=True, help=t("待检查程序文件", "candidate program file"))
        cmd.add_argument("--contract", type=Path, required=True, help=t("实验要求 JSON 文件", "experiment requirements JSON file"))
        cmd.add_argument("--output", type=Path, required=True, help=t("run 使用新目录；check 使用已保存的实验目录", "new directory for run; retained experiment directory for check"))
    args = parser.parse_args(argv)
    try:
        result = (run if args.command == "run" else check)(args.candidate, args.contract, args.output)
    except (OSError, ValueError) as exc:
        parser.exit(2, render_error({"error": type(exc).__name__, "detail": str(exc)}, language=args.lang) + "\n")
    if args.human:
        try:
            print(render_report(result, language=args.lang, details=args.details, operation=args.command))
        except Exception as exc:
            print(t("无法生成报告。下面是原始结果。", "The readable view could not be produced. The original result follows."))
            print(t("技术详情：", "Technical details: ") + str(exc))
            print(dumps(result))
    else:
        print(dumps(result))
    return 0 if result["delivery_eligible"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
