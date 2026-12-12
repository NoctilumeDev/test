"""Exercise the installed CLI in three fresh, local SQLite experiments.

Run with the installed package's Python and -I. Choose two unused directories
outside the repository. Only E13's newly created export is deliberately changed.
Rerun this script for a new experiment. Archived destination paths describe the
original machine, so a moved archive does not establish a fresh readback.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from unittest.mock import patch
import zipfile

VERDICT = "DELIVERY_VERDICT_MISMATCH"
ARTIFACT = "DELIVERY_ARTIFACT_MISMATCH"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory(root):
    return {p.relative_to(root).as_posix(): {"sha256": digest(p), "mtime_ns": p.stat().st_mtime_ns}
            for p in sorted(root.rglob("*")) if p.is_file()}


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def make_case(folder, case):
    """Keep the injected fault outside M and restore the original path before review."""
    from yanji.artifacts import tree_identity
    from yanji.examples import sample
    from yanji.proof import evaluate
    from yanji.workflow import Product

    sample_folder = folder / "example"
    example = sample("ledger", sample_folder)
    program = Path(example["workspace"]) / "candidate.py"
    broken, fixed = sample_folder / "broken" / "candidate.py", Path(example["repair"])
    product = Product(folder / "host")
    product.create("demo", json.loads(Path(example["contract"]).read_bytes()), program.parent)
    destination = folder / "delivery"
    exported = destination / "artifact" / "candidate.py"

    if case == "e04":
        def change_return(contract, request, observations, output):
            actual = evaluate(contract, request, observations, output)
            assert actual["m_verdict"] == "FAIL"
            return {**actual, "m_verdict": "PASS"}

        # The host sees the same incorrect return during verification and export.
        with patch("yanji.workflow.evaluate", side_effect=change_return) as calls:
            checked = product.verify("demo")
            assert checked["delivery_eligible"] is True
            product.deliver("demo", destination)
        assert calls.call_count >= 2 and exported.read_bytes() == broken.read_bytes()
    elif case == "e13":
        shutil.copyfile(fixed, program)
        checked = product.verify("demo")
        assert checked["m_verdict"] == "PASS" and checked["delivery_eligible"] is True
        product.deliver("demo", destination)
        assert exported.read_bytes() == fixed.read_bytes()
        assert tree_identity(exported.parent)["sha256"] == checked["request"]["candidate_sha256"]
        # Change just the disposable exported copy. Leave the checked files,
        # source verdict, received verdict and receipt untouched.
        shutil.copyfile(broken, exported)
        assert exported.read_bytes() != fixed.read_bytes()
    else:
        raise ValueError(case)


def run(workspace, evidence):
    import yanji
    from yanji.artifacts import tree_identity
    from veritrail.canonical import sha256_json

    if not __debug__ or not sys.flags.isolated or "site-packages" not in str(yanji.__file__):
        raise RuntimeError("Use the installed package's Python with -I, without -O")
    if workspace.is_relative_to(evidence) or evidence.is_relative_to(workspace):
        raise ValueError("Choose separate directories")
    workspace.mkdir(parents=True, exist_ok=False)
    evidence.mkdir(parents=True, exist_ok=False)
    output = evidence / "outputs"
    output.mkdir()
    commands = []

    def command(name, args, *, human=False):
        argv = [sys.executable, "-I", "-X", "utf8", "-m", "yanji", *args]
        process = subprocess.run(argv, capture_output=True, cwd=workspace, timeout=180)
        stdout = output / (name + (".txt" if human else ".json"))
        stderr = output / (name + ".stderr.txt")
        stdout.write_bytes(process.stdout)
        stderr.write_bytes(process.stderr)
        commands.append({"name": name, "argv": argv, "returncode": process.returncode,
                         "stdout": stdout.relative_to(evidence).as_posix(), "stdout_sha256": digest(stdout),
                         "stderr": stderr.relative_to(evidence).as_posix(), "stderr_sha256": digest(stderr)})
        save(evidence / "commands.json", commands)
        assert process.returncode == 0, (name, stdout, stderr)
        return process.stdout.decode("utf-8") if human else json.loads(process.stdout)

    # The bundled script repairs the failing program. This is a real command
    # and a real SQLite check, not a test of an AI model or a cloud sandbox.
    normal = command("normal-demo", ["demo", "--output", "normal"])
    assert normal["broken"]["m_verdict"] == "FAIL" and normal["repaired"]["m_verdict"] == "PASS"
    for case in ("e04", "e13"):
        make_case(workspace / case, case)

    before = inventory(workspace)
    save(evidence / "readonly-files.json", before)
    results = {}
    for case in ("normal", "e04", "e13"):
        folder = workspace / case
        delivery, = (folder / "host/demo/deliveries").iterdir()
        source = delivery / "source/acceptance-report.json"
        received = delivery / "received.json"
        outcome = json.loads((delivery / "outcome.json").read_bytes())
        original = json.loads(source.read_bytes())
        inbound = json.loads(received.read_bytes())
        receipt = folder / "delivery/receipt.json"
        assert outcome["status"] == "DELIVERED" and outcome["published"] is True
        assert original["acceptance_id"] == inbound["delivery_id"] == outcome["delivery_id"] == delivery.name
        assert original["verdict"] == ("FAIL" if case == "e04" else "PASS")
        assert inbound["m_verdict"] == "PASS" and inbound["delivery_eligible"] is True
        assert digest(receipt) == digest(delivery / "receipt.json") == outcome["receipt_sha256"]
        expected = original["subject"]["version"]
        actual = tree_identity(folder / "delivery/artifact")["sha256"]
        assert expected == inbound["candidate_sha256"] == outcome["candidate_sha256"]
        assert (actual == expected) == (case != "e13")

        args = ["--store", case + "/host", "reconcile", "--task", "demo", "--delivery", case + "/delivery"]
        report = command(case + "-reconcile", args)
        assert report["schema_version"] == "yanji-reconciliation/1"
        codes = {issue["code"] for issue in report["findings"]}
        assert (VERDICT in codes) == (case == "e04"), (case, codes)
        assert (ARTIFACT in codes) == (case == "e13"), (case, codes)
        row, = report["deliveries"]
        assert row["delivery_id"] == delivery.name and row["published"] is True
        assert row["source_verdict"] == original["verdict"] and row["received_verdict"] == inbound["m_verdict"]
        assert row["actual_sha256"] == actual and row["readback"] == ("CHANGED" if case == "e13" else "MATCH")
        if case == "normal":
            assert not codes, codes
            agent, = report["agent_runs"]
            assert agent["action"] == "candidate" and agent["process_status"] == "COMPLETED" and not agent["issues"]

        for lang in ("zh", "en"):
            text = command(f"{case}-reconcile-{lang}", [*args, "--human", "--lang", lang], human=True)
            assert text.strip() and not text.lstrip().startswith("{")
            if case == "e04":
                assert "FAIL" in text and "PASS" in text
            for label, file, kind, key in (("source", source, "acceptance_report", "verdict"),
                                            ("received", received, "delivery_input", "m_verdict")):
                view = command(f"{case}-{label}-{lang}", ["records", "--input", file.relative_to(workspace).as_posix(),
                                                           "--lang", lang])
                assert view["schema_version"] == "yanji-record-view/1" and view["language"] == lang
                assert view["record_type"] == kind and view["field_notes"][key]
                raw = json.loads(file.read_bytes())
                assert view["result"][key] == raw[key] and sha256_json(view["original"]) == sha256_json(raw)
        results[case] = {"delivery_id": delivery.name, "source_verdict": original["verdict"],
                         "received_verdict": inbound["m_verdict"], "published": outcome["published"],
                         "checked_sha256": expected, "actual_sha256": actual, "readback": row["readback"],
                         "finding_codes": sorted(codes)}
    assert inventory(workspace) == before, "Read-only commands changed the saved records or exported files"
    archive = evidence / "raw-runs.zip"
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as bundle:
        for name in before:
            bundle.write(workspace / name, name)
    summary = {"completed_at_utc": datetime.now(timezone.utc).isoformat(), "cases": results,
               "script_sha256": digest(Path(__file__)), "installed_module": str(yanji.__file__),
               "command_count": len(commands), "read_only_file_count": len(before),
               "read_only_bytes_and_mtimes_unchanged": True, "raw_runs_archive": archive.name,
               "raw_runs_sha256": digest(archive), "human_comprehension_acceptance": "NOT_PERFORMED"}
    save(evidence / "summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    options = parser.parse_args()
    run(options.workspace.resolve(), options.evidence.resolve())
