"""Installed examples: bounded experiments, not prequalified arbitrary domains."""
from __future__ import annotations

import json
import shutil
from pathlib import Path


def sample(domain: str, output: Path) -> dict:
    source = Path(__file__).parent / "data" / domain
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    shutil.copytree(source, output, dirs_exist_ok=True)
    (output / "workspace").mkdir()
    contract = json.loads((output / "contract.json").read_text(encoding="utf-8"))
    entrypoint = contract["artifact"]["entrypoint"]
    shutil.copyfile(output / "broken" / entrypoint, output / "workspace" / entrypoint)
    return {"domain": domain, "root": str(output), "contract": str(output / "contract.json"),
            "workspace": str(output / "workspace"), "repair": str(output / "fixed" / entrypoint),
            "scope": contract["scope"]}


def demo(output: Path) -> dict:
    from .store import write_json
    from .workflow import Product
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    example = sample("ledger", output / "example")
    contract = json.loads(Path(example["contract"]).read_text(encoding="utf-8"))
    product = Product(output / "host")
    product.create("demo", contract, Path(example["workspace"]))
    failed = product.verify("demo")
    if failed["m_verdict"] != "FAIL" or failed["delivery_eligible"]:
        raise RuntimeError("Broken example did not establish the expected counterexample")
    # A deterministic worker exercises the provider-neutral protocol. It is not
    # an AI-model evaluation; real independent SQLite experiments judge output.
    worker = output / "scripted_worker.py"
    worker.write_text(
        "import json, shutil, sys\n"
        "from pathlib import Path\n"
        "request=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))\n"
        "shutil.copyfile(sys.argv[3], Path(request['workspace'])/'candidate.py')\n"
        "Path(sys.argv[2]).write_text(json.dumps({'action':'candidate'}),encoding='utf-8')\n",
        encoding="utf-8")
    spec = {"argv": ["{python}", "-I", str(worker), "{request}", "{response}", example["repair"]],
            "timeout_seconds": 30}
    fixed = product.run_agent("demo", spec, 1)
    if not fixed["delivery_eligible"]:
        raise RuntimeError("Repaired example did not qualify: " + json.dumps(fixed))
    exported = product.deliver("demo", output / "delivery")
    result = {"kind": "scripted-agent-protocol-demo-with-real-sqlite-verification",
              "broken": failed, "repaired": fixed, "delivery": exported,
              "human_time_savings_measured": False}
    write_json(output / "summary.json", result)
    return result
