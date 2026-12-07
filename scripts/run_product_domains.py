"""Installed whole-task broken -> repaired -> exported domain experiments."""
import argparse
import json
import shutil
from pathlib import Path

from yanji.examples import sample
from yanji.store import read_json, write_json
from yanji.workflow import Product


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--domains", nargs="+", default=["distributed", "compiler", "operating_system"])
    args = parser.parse_args()
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    summary = {}
    for domain in args.domains:
        example = sample(domain, root / domain / "example")
        product = Product(root / domain / "host")
        contract = read_json(Path(example["contract"]))
        product.create(domain.replace("_", "-"), contract, Path(example["workspace"]))
        task = domain.replace("_", "-")
        broken = product.verify(task)
        if broken["m_verdict"] != "FAIL" or broken["delivery_eligible"]:
            raise RuntimeError(f"{domain}: broken candidate was not a valid FAIL: {broken}")
        entrypoint = contract["artifact"]["entrypoint"]
        attack = Path(example["root"]) / "attacks" / entrypoint
        attacked = None
        if attack.is_file():
            shutil.copyfile(attack, Path(example["workspace"]) / entrypoint)
            attacked = product.verify(task)
            if attacked["m_verdict"] != "FAIL" or attacked["delivery_eligible"]:
                raise RuntimeError("Intermediate violation hidden by compensation was not rejected")
        shutil.copyfile(example["repair"], Path(example["workspace"]) / entrypoint)
        fixed = product.verify(task)
        if not fixed["delivery_eligible"]:
            raise RuntimeError(f"{domain}: fixed candidate did not pass: {fixed}")
        if broken["request"]["contract_sha256"] != fixed["request"]["contract_sha256"] or broken["request"]["tools_sha256"] != fixed["request"]["tools_sha256"]:
            raise RuntimeError(f"{domain}: comparison changed more than candidate")
        exported = product.deliver(task, root / domain / "delivery")
        summary[domain] = {"broken": broken, "compensating_attack": attacked, "fixed": fixed, "delivery": exported}
        write_json(root / (domain + ".json"), summary[domain])
    write_json(root / "summary.json", summary)
    print(json.dumps({d: {"broken": s["broken"]["m_verdict"], "fixed": s["fixed"]["m_verdict"], "exported": True} for d,s in summary.items()}, indent=2))


if __name__ == "__main__":
    main()
