"""Run the installed CLI and save its actual output for a language review.

Use the installed package's Python with -I and two separate, fresh directories.
Unzip raw-runs.zip and run the saved relative explain commands from its root.
The repair copies the bundled fixed example; no AI model is involved.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory(root):
    return {p.relative_to(root).as_posix(): {
        "sha256": digest(p), "mtime_ns": p.stat().st_mtime_ns
    } for p in sorted(root.rglob("*")) if p.is_file()}


def check_snapshots(folder, name):
    """Compare the two payment scenarios with the saved database snapshots."""
    expected = {"fail": ((750, 250, 2), (875, 0, 0)), "pass": ((875, 125, 1), (1000, 0, 0))}
    for case, (payer, recipient, count) in zip(("concurrent", "rollback"), expected[name]):
        snapshot = json.loads((folder / "checks" / "domain" / case / "snapshot.json").read_bytes())
        before, after = snapshot["before"], snapshot["after"]
        assert before["accounts"] == {"payer": 1000, "merchant": 0} and before["ledger"] == []
        assert after["accounts"] == {"payer": payer, "merchant": recipient}
        entries = [(row["business_id"], row["amount"]) for row in after["ledger"]]
        assert entries == [("payment-" + case, 125)] * count, (case, entries)


def check_report(name, language, text, *, saved):
    zh = language == "zh"
    first = text.splitlines()[0]
    title = {"fail": ("验收未通过", "Acceptance checks failed"),
             "pass": ("验收通过", "Acceptance checks passed"),
             "pending": ("原因排查", "Diagnosis pending"),
             "diagnosis": ("原因排查通过", "Diagnosis passed")}[name][not zh]
    code = {"fail": "FAIL", "pass": "PASS", "pending": "PENDING", "diagnosis": "PASS"}[name]
    assert first.startswith(title) and code in first, (name, first)
    footer = "没有重新运行实验" if zh else "did not rerun the experiment"
    assert (footer in text) == saved, (name, language, saved)
    counts = {
        "fail": ("4 项通过，2 项未通过，0 项尚未判断", "4 passed, 2 failed, 0 unresolved"),
        "pass": ("6 项通过，0 项未通过，0 项尚未判断", "6 passed, 0 failed, 0 unresolved"),
        "pending": ("65 项相符，2 项不符，20 项尚未判断", "65 matched, 2 did not match, 20 unresolved"),
        "diagnosis": ("83 项相符，4 项不符，0 项尚未判断", "83 matched, 4 did not match, 0 unresolved"),
    }
    assert counts[name][not zh] in text, (name, language, text[:500])
    if name == "fail":
        assert ("应转 125，实际转了 250" if zh else "charged 250 instead of 125") in text
        assert ("付款方少了 125" if zh else "still short 125") in text
        assert all(item in text for item in ("1000 → 750", "0 → 250", "1000 → 875", "0 → 0"))
        assert ("2 条流水" if zh else "2 entries") in text
    elif name == "pass":
        assert all(item in text for item in ("1000 → 875", "0 → 125", "1000 → 1000", "0 → 0"))
        assert ("1 条流水" if zh else "1 entry") in text
    else:
        assert ("不等于程序已修好" if zh else "does not mean the program is fixed") in text
        assert ("预测" if zh else "predictions") in text
        assert "COMPLETED" in text
        if name == "pending":
            assert ("证据不够" if zh else "We don't have enough evidence yet") in first
            assert ("入账条数未记录" if zh else "entry count unavailable") in text
            assert "任务未完成" not in text and "checks are incomplete" not in text
        else:
            assert ("余额 14，入账 2 次" if zh else "balance 14, 2 entries") in text


def run(workspace, evidence):
    import yanji.human
    if not __debug__:
        raise RuntimeError("Remove -O so the checks run")
    if workspace.is_relative_to(evidence) or evidence.is_relative_to(workspace):
        raise ValueError("Use separate directories for the workspace and the evidence")
    assert "site-packages" in str(yanji.human.__file__), "Use the installed package"
    workspace.mkdir(parents=True, exist_ok=False)
    output = evidence / "outputs"
    output.mkdir(parents=True, exist_ok=False)
    records = []

    def command(name, arguments, expected=0, module="yanji", machine=False):
        argv = [sys.executable, "-I", "-X", "utf8", "-m", module, *map(str, arguments)]
        process = subprocess.run(argv, cwd=workspace, capture_output=True, timeout=180)
        stdout, stderr = output / (name + ".txt"), output / (name + ".stderr.txt")
        stdout.write_bytes(process.stdout)
        stderr.write_bytes(process.stderr)
        record = {"name": name, "argv": argv, "returncode": process.returncode,
                  "expected_returncode": expected, "stdout": stdout.relative_to(evidence).as_posix(),
                  "stderr": stderr.relative_to(evidence).as_posix(),
                  "stdout_sha256": digest(stdout), "stderr_sha256": digest(stderr)}
        records.append(record)
        (evidence / "commands.json").write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
        assert process.returncode == expected, (name, process.returncode, process.stderr.decode("utf-8"))
        text = process.stdout.decode("utf-8")
        return json.loads(text) if machine else text

    languages = ("zh", "en")
    for language in languages:
        heading = "用法：" if language == "zh" else "usage: "
        for subcommand in (None, "verify", "explain"):
            help_text = command(f"help-{subcommand or 'main'}-{language}",
                                ["--lang", language, *([subcommand] if subcommand else []), "--help"])
            assert help_text.startswith(heading) and "--lang" in help_text
            if subcommand == "explain":
                assert all(option in help_text for option in ("--input", "--attempt", "--details"))
        help_text = command(f"help-testlab-{language}", ["--lang", language, "--help"], module="testlab")
        assert help_text.startswith(heading) and "--lang" in help_text

    sample = workspace / "example"
    host = workspace / "host"
    command("sample-machine", ["sample", "--domain", "ledger", "--output", sample], machine=True)
    command("init-machine", ["--store", host, "init", "--task", "payment",
            "--contract", sample / "contract.json", "--workspace", sample / "workspace"], machine=True)
    failed = command("verify-fail-machine", ["--store", host, "verify", "--task", "payment"], 2, machine=True)
    assert failed["m_verdict"] == "FAIL" and failed["delivery_eligible"] is False
    for language in languages:
        text = command(f"verify-fail-{language}", ["--store", host, "verify", "--task", "payment", "--human", "--lang", language], 2)
        check_report("fail", language, text, saved=False)

    shutil.copyfile(sample / "fixed" / "candidate.py", sample / "workspace" / "candidate.py")
    for language in languages:
        text = command(f"verify-pass-{language}", ["--human", "--lang", language, "--store", host, "verify", "--task", "payment"])
        check_report("pass", language, text, saved=False)
    passed = command("status-pass-machine", ["--store", host, "status", "--task", "payment"], machine=True)
    assert passed["m_verdict"] == "PASS" and passed["delivery_eligible"] is True
    for language in languages:
        text = command(f"status-pass-{language}", ["--lang", language, "--store", host, "status", "--task", "payment", "--human"])
        check_report("pass", language, text, saved=False)
    command("deliver-machine", ["--store", host, "deliver", "--task", "payment", "--output", workspace / "delivery"], machine=True)
    assert (workspace / "delivery" / "artifact" / "candidate.py").read_bytes() == (sample / "fixed" / "candidate.py").read_bytes()

    method_root = workspace / "method"
    method = command("method-demo-machine", ["method-demo", "--output", method_root], machine=True)
    diagnosis = method["results"]["normal"]
    pending = method["results"]["missing-mechanism"]
    assert diagnosis["m_verdict"] == "PASS"
    assert pending["m_verdict"] == "PENDING" and pending["execution_status"] == "COMPLETED"

    for language in languages:
        zh = language == "zh"
        error = command(f"error-missing-file-{language}", ["explain", "--input", "absent.json", "--lang", language], 1)
        assert ("找不到" if zh else "not found") in error.splitlines()[0] and "absent.json" in error
        for name, extra in (("arguments", []), ("both", ["--input", "a.json", "--attempt", "folder"])):
            command(f"error-{name}-{language}", ["explain", "--lang", language, *extra], 2)
            message = (output / f"error-{name}-{language}.stderr.txt").read_text(encoding="utf-8")
            marker = "技术详情" if zh else "Technical details"
            assert marker in message and all(arg in message.split(marker)[0] for arg in ("--attempt", "--input"))
            if name == "arguments":
                assert ("缺少 --input" if zh else "Choose --input") in message
        existing = command(f"error-existing-output-{language}", ["--human", "--lang", language, "--store", host,
                           "deliver", "--task", "payment", "--output", workspace / "delivery"], 1)
        assert ("输出目录已经存在" if zh else "output directory already exists") in existing.splitlines()[0]
    error = command("error-missing-file-machine", ["--store", host, "init", "--task", "missing",
                    "--contract", workspace / "absent.json", "--workspace", sample / "workspace"], 1, machine=True)
    assert error["error"] == "ArtifactError" and error["delivery_eligible"] is False
    assert error["detail"].startswith("Path does not exist: ")

    cases = {}
    for name, base, result in (("fail", host, failed), ("pass", host, passed),
                               ("pending", method_root / "host", pending),
                               ("diagnosis", method_root / "host", diagnosis)):
        request = result["request"]
        folder = base / request["task_id"] / "attempts" / request["attempt_id"]
        cases[name] = folder.relative_to(workspace).as_posix()
    before = inventory(workspace)
    for name, relative in cases.items():
        folder = workspace / relative
        request = json.loads((folder / "request.json").read_bytes())
        original = json.loads((folder / "acceptance" / "acceptance-report.json").read_bytes())
        if name in ("fail", "pass"):
            check_snapshots(folder, name)
        for language in languages:
            for details in (False, True):
                suffix = "-details" if details else ""
                args = ["explain", "--attempt", relative, "--lang", language]
                text = command(f"explain-{name}-{language}{suffix}", args + (["--details"] if details else []))
                check_report(name, language, text, saved=True)
                assert original["verdict"] in text.splitlines()[0]
                for item in (folder.name, request["candidate_sha256"][:12], request["created_at"], original["created_at"]):
                    assert item in text, (name, language, item)
                if details:
                    assert request["candidate_sha256"] in text and "acceptance/acceptance-report.json" in text
                    if name in ("fail", "pass"):
                        assert "checks/domain/concurrent/snapshot.json" in text and "checks/domain/rollback/snapshot.json" in text
                    else:
                        assert "checks/sqlite/first_intervention.json" in text
            single = command(f"input-{name}-{language}", ["explain", "--input", relative + "/result.json", "--lang", language])
            assert original["verdict"] in single.splitlines()[0] and folder.name in single
            assert "1000 →" not in single and "balance 14," not in single and "余额 14，" not in single
            if name in ("fail", "pass"):
                assert "--attempt" in single
    for language in languages:
        command(f"explain-receipt-{language}", ["explain", "--input", "delivery/receipt.json", "--lang", language])
    after = inventory(workspace)
    assert before == after, "Reading reports changed retained files"
    (evidence / "readonly-files.json").write_text(json.dumps(before, ensure_ascii=False, indent=2), encoding="utf-8")
    archive = evidence / "raw-runs.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        for path in sorted(workspace.rglob("*")):
            if path.is_file():
                bundle.write(path, path.relative_to(workspace).as_posix())
    summary = {"completed_at_utc": datetime.now(timezone.utc).isoformat(),
               "installed_human_module": str(yanji.human.__file__),
               "attempt_folders": cases, "languages": languages,
               "command_count": len(records), "command_exit_codes_match": True,
               "failure_result": failed["m_verdict"], "repaired_result": passed["m_verdict"],
               "missing_evidence_result": pending["m_verdict"],
               "missing_evidence_execution_status": pending["execution_status"],
               "diagnosis_result": diagnosis["m_verdict"],
               "read_only_file_count": len(before), "read_only_bytes_and_mtimes_unchanged": True,
               "raw_runs_archive": archive.name, "raw_runs_sha256": digest(archive),
               "human_comprehension_acceptance": "NOT_PERFORMED"}
    (evidence / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    arguments = parser.parse_args()
    run(arguments.workspace.resolve(), arguments.evidence.resolve())
