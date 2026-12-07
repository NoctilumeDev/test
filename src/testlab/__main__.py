from __future__ import annotations

import argparse
import json
from pathlib import Path

from testlab.harness import check, run


def main() -> int:
    parser = argparse.ArgumentParser(description="Bounded M acceptance experiments. The selected contract chooses a trusted domain observer.")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "check"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--candidate", type=Path, required=True)
        cmd.add_argument("--contract", type=Path, required=True)
        cmd.add_argument("--output", type=Path, required=True, help="New run directory for run; retained run directory for check")
    args = parser.parse_args()
    try:
        result = (run if args.command == "run" else check)(args.candidate, args.contract, args.output)
    except (OSError, ValueError) as exc:
        parser.exit(2, f"{type(exc).__name__}: {exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["delivery_eligible"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
