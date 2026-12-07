"""Require actual FAIL/PASS pairs and post-run checks; unavailable is not success.

Run with an installed package (python -I scripts/run_domains.py) or PYTHONPATH=src.
Each candidate is a known defect/control fixture, not an unseen benchmark.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from testlab.harness import check, read_json, run, write_json


ROOT = Path(__file__).resolve().parents[1]
CASES = {
    "distributed": ("distributed-v1.json", ".py"),
    "compiler": ("compiler-v1.json", ".py"),
    "operating_system": ("operating-system-v1.json", ".c"),
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--domains", nargs="+", choices=sorted(CASES), default=list(CASES))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    summary = {"scope": "bounded known-defect controls; no general production claim", "domains": {}}
    success = True
    for domain in args.domains:
        contract_name, suffix = CASES[domain]
        contract = ROOT / "contracts" / contract_name
        attempts = {}
        for label, filename, expected in (("broken", "candidate", "FAIL"), ("fixed", "candidate_fixed", "PASS")):
            candidate = ROOT / "experiments" / domain / (filename + suffix)
            target = output / domain / label
            result = run(candidate, contract, target)
            request = read_json(target / "request.json")
            attempts[label] = {"result": result, "request": request}
            success = success and result["m_verdict"] == expected
            success = success and result["delivery_eligible"] == (label == "fixed")
            if label == "fixed":
                readback = check(candidate, contract, target)
                attempts[label]["readback"] = readback
                success = success and readback["delivery_eligible"]
        paired = all(attempts["broken"]["request"][key] == attempts["fixed"]["request"][key] for key in ("contract_sha256", "tools_sha256"))
        if domain == "distributed":
            candidate = ROOT / "experiments" / domain / "candidate_compensating.py"
            target = output / domain / "compensating"
            result = run(candidate, contract, target)
            request = read_json(target / "request.json")
            attempts["compensating"] = {"result": result, "request": request}
            success = success and result["m_verdict"] == "FAIL" and not result["delivery_eligible"]
            paired = paired and all(request[key] == attempts["fixed"]["request"][key] for key in ("contract_sha256", "tools_sha256"))
        success = success and paired
        summary["domains"][domain] = {"same_contract_and_tools": paired, "attempts": attempts}
    summary["expected_results_observed"] = bool(success)
    write_json(output / "summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
