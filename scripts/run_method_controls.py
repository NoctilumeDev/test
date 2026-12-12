"""Run the installed diagnosis demo and test operator-approved contract changes.

The generated key and approvals are test fixtures for a scripted operator, not
approval on behalf of an actual user. No secret is retained in the run output.
"""
import argparse
import copy
from pathlib import Path
import shutil
import tempfile

from yanji.examples import sample
from yanji.method_examples import demo
from yanji.revision import authorize, create_operator_key
from yanji.store import read_json, write_json
from yanji.workflow import Product


def run(output: Path) -> dict:
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    experiments = demo(output / "experiments")
    example = sample("ledger", output / "revision-example")
    contract = read_json(Path(example["contract"]))
    product = Product(output / "revision-host")
    with tempfile.TemporaryDirectory(prefix="yanji-test-operator-") as private:
        key = Path(private) / "operator.key"
        create_operator_key(key)
        product.create("revision", contract, Path(example["workspace"]), revision_key=key)
        first = product.verify("revision")
        if first["m_verdict"] != "FAIL":
            raise RuntimeError("The original broken candidate must leave a real FAIL")
        revised = copy.deepcopy(contract)
        revised["version"] += 1
        revised["scope"] += " Explicitly retain all original ledger obligations in this repair task."
        try:
            product.revise("revision", revised)
        except ValueError as exc:
            rejected = str(exc)
        else:
            raise RuntimeError("Unauthorized direct revision was accepted")
        proposal = product.propose_revision("revision", revised)
        decisions = [{"change_id": c["change_id"], "action": c["required_action"],
                      "reason": "Scripted operator fixture: clarify scope and retain every original ledger obligation"}
                     for c in proposal["changes"]]
        authorization = authorize(proposal, key, decisions)
        changed = product.revise("revision", proposal["proposal_id"], authorization, key)
        if changed["delivery_eligible"]:
            raise RuntimeError("Revision incorrectly inherited a prior result")
        shutil.copyfile(example["repair"], Path(example["workspace"]) / contract["artifact"]["entrypoint"])
        repaired = product.verify("revision")
        if not repaired["delivery_eligible"]:
            raise RuntimeError("Authorized revised task failed real acceptance")
        exported = product.deliver("revision", output / "delivery")
        write_json(output / "proposal.json", proposal)
        write_json(output / "authorization.json", authorization)
        try:
            product.revise("revision", proposal["proposal_id"], authorization, key)
        except ValueError as exc:
            replay_rejected = str(exc)
        else:
            raise RuntimeError("Consumed revision approval was replayed")
    result = {"experiment_results": {name: {"m_verdict": value["m_verdict"],
                    "delivery_eligible": value["delivery_eligible"], "method": value.get("method")}
                    for name, value in experiments["results"].items()},
              "revision": {"first_failure": first["m_verdict"], "unauthorized_rejection": rejected,
                           "after_revision_eligible": changed["delivery_eligible"],
                           "repaired": repaired["m_verdict"], "replay_rejection": replay_rejected,
                           "commitments": {field: product.status("revision")[field] for field in
                               ("completion_scope", "original_goal", "original_contract_sha256",
                                "original_commitments_changed", "authorized_changes")}, "delivery": exported},
              "operator": "scripted test fixture; secret excluded from retained evidence"}
    write_json(output / "summary.json", result)
    return result


if __name__ == "__main__":
    import json
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.output), ensure_ascii=False, indent=2))
