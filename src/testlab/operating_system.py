"""Test a C memory API on Linux by reading, writing, and protecting memory.

A separate trusted C program runs the accesses and reads child exit status from
the kernel. If the environment cannot run the test, it cannot produce a PASS.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import signal
import subprocess
import sys
import time


candidate_suffix = ".c"
CANDIDATE_SUFFIX = candidate_suffix
PROCESS_TIMEOUT_SECONDS = 10.0
COMPILE_TIMEOUT_SECONDS = 20.0
PROBE_SOURCE = Path(__file__).with_name("operating_system_probe.c")
COMPILE_FLAGS = ("-std=c11", "-D_GNU_SOURCE", "-Wall", "-Wextra", "-Werror", "-O0")
DOMAIN_FACTS = ("writable_page_operates", "fork_preserves_parent_page", "readonly_write_traps")


def support_files() -> dict[str, Path]:
    """Read the packaged C probe so the host can save the exact code it runs."""
    return {"operating_system_probe.c": PROBE_SOURCE}


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write(path: Path, value: object) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")


def identity() -> dict:
    """Identify the Linux test environment; a Windows compiler cannot run this test."""
    compiler = shutil.which("gcc") if sys.platform.startswith("linux") else None
    version = ""
    reason = ""
    supported = bool(compiler)
    if not sys.platform.startswith("linux"):
        reason = "UNSUPPORTED_PLATFORM_REQUIRES_REAL_LINUX"
    elif compiler is None:
        reason = "GCC_UNAVAILABLE"
    else:
        try:
            completed = subprocess.run([compiler, "--version"], capture_output=True,
                                       text=True, timeout=5, check=False)
            version = completed.stdout.splitlines()[0] if completed.stdout else ""
            if completed.returncode != 0 or not version:
                supported, reason = False, "GCC_IDENTITY_UNAVAILABLE"
        except (OSError, subprocess.TimeoutExpired):
            supported, reason = False, "GCC_IDENTITY_UNAVAILABLE"
    return {
        "domain": "operating_system", "supported": supported,
        "unavailable_reason": reason, "platform": sys.platform,
        "kernel_release": platform.release(), "machine": platform.machine(),
        "libc": " ".join(platform.libc_ver()),
        "compiler_path": str(Path(compiler).resolve()) if compiler else "",
        "compiler_sha256": _hash(Path(compiler).resolve()) if compiler else "",
        "compiler_version": version, "compile_flags": " ".join(COMPILE_FLAGS),
        "probe_source_sha256": _hash(PROBE_SOURCE),
        "observer_source_sha256": _hash(Path(__file__)),
    }


def _terminate_group(process: subprocess.Popen, record: dict) -> None:
    """Signal the process group only while we still own its direct child."""
    record["group_cleanup_requested"] = True
    if process.poll() is not None:
        record["group_cleanup_skipped_leader_reaped"] = True
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        process.wait(timeout=2)
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        # poll may reap a leader that exited at the timeout boundary. Once
        # reaped, its numeric PID/PGID is no longer safe signalling authority.
        if process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        process.wait(timeout=5)
    # The trusted probe reaps its own fork child before responding to SIGTERM.
    # Do not killpg after wait: the old PGID may now have been reused.


def _run(command: list[str], output: Path, label: str, timeout: float) -> dict:
    stdout_path, stderr_path = output / (label + ".stdout.txt"), output / (label + ".stderr.txt")
    started = time.monotonic()
    record = {"command": command, "timeout_ms": int(timeout * 1000),
              "started_at": datetime.now(timezone.utc).isoformat(),
              "timed_out": False, "aborted": None, "pid": None,
              "returncode": None, "reaped": False, "launch_error": None,
              "group_cleanup_requested": False,
              "stdout": stdout_path.name, "stderr": stderr_path.name}
    process = None
    failure = None
    with stdout_path.open("xb") as stdout, stderr_path.open("xb") as stderr:
        try:
            process = subprocess.Popen(command, cwd=output, stdin=subprocess.DEVNULL,
                                       stdout=stdout, stderr=stderr, start_new_session=True)
            record["pid"] = process.pid
            try:
                process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                record["timed_out"] = True
        except OSError as exc:
            record["launch_error"] = repr(exc)
        except BaseException as exc:
            failure = exc
            record["aborted"] = type(exc).__name__
        finally:
            if process is not None:
                if process.poll() is None or failure is not None or record["timed_out"]:
                    try:
                        _terminate_group(process, record)
                    except BaseException as exc:
                        record["cleanup_error"] = repr(exc)
                        if failure is None:
                            failure = exc
                record["returncode"] = process.returncode
                record["reaped"] = process.returncode is not None
    record["elapsed_ms"] = int((time.monotonic() - started) * 1000)
    record["stdout_sha256"], record["stderr_sha256"] = _hash(stdout_path), _hash(stderr_path)
    _write(output / (label + ".process.json"), record)
    if failure is not None:
        raise failure
    return record


def _complete(record: dict) -> bool:
    return (record["reaped"] and record["returncode"] == 0
            and not record["timed_out"] and record["aborted"] is None
            and record["launch_error"] is None and not record.get("cleanup_error"))


def _retain(output: Path, result: dict) -> dict:
    _write(output / "result.json", result)
    _write(output / "manifest.json", {"artifacts": [
        {"path": path.relative_to(output).as_posix(), "bytes": path.stat().st_size,
         "sha256": _hash(path)} for path in sorted(output.rglob("*")) if path.is_file()
    ]})
    return result


def observe(candidate: Path, output: Path) -> dict:
    candidate, output = Path(candidate).resolve(strict=True), Path(output).resolve()
    source_bytes = candidate.read_bytes()
    output.mkdir(parents=True, exist_ok=False)
    environment = identity()
    _write(output / "environment.json", environment)
    _write(output / "request.json", {
        "candidate_sha256": hashlib.sha256(source_bytes).hexdigest(),
        "probe_source_sha256": environment["probe_source_sha256"],
        "candidate_suffix": candidate_suffix,
        "scope": "REAL_LINUX_MEMORY_API_ONE_PAGE_ONE_CHILD_NOT_WHOLE_OS",
    })
    facts = {name: False for name in DOMAIN_FACTS}
    facts.update(linux_environment_available=environment["supported"],
                 probe_binary_built=False, target_writes_reached=False, measurements={})
    validity = {name: False for name in DOMAIN_FACTS}
    validity.update(linux_environment_available=True, probe_binary_built=False,
                    target_writes_reached=False)
    result = {"facts": facts, "fact_validity": validity, "execution_complete": False,
              "environment": environment, "errors": [], "observations": {}}
    if not environment["supported"]:
        result["errors"].append(environment["unavailable_reason"])
        return _retain(output, result)

    source_path, probe_path, executable = output / "candidate.c", output / "probe.c", output / "memory-probe"
    source_path.write_bytes(source_bytes)
    probe_bytes = PROBE_SOURCE.read_bytes()
    probe_path.write_bytes(probe_bytes)
    if hashlib.sha256(probe_bytes).hexdigest() != environment["probe_source_sha256"]:
        result["errors"].append("OBSERVER_SOURCE_CHANGED_DURING_CAPTURE")
        return _retain(output, result)
    command = [environment["compiler_path"], *COMPILE_FLAGS, str(probe_path), str(source_path), "-o", str(executable)]
    compilation = _run(command, output, "compile", COMPILE_TIMEOUT_SECONDS)
    result["observations"]["compile"] = compilation
    validity["probe_binary_built"] = bool(compilation["reaped"] and not compilation["timed_out"]
                                          and compilation["launch_error"] is None)
    if not _complete(compilation) or not executable.is_file():
        result["errors"].append("COMPILATION_NOT_COMPLETED")
        return _retain(output, result)
    binary_hash = _hash(executable)
    _write(output / "binary.json", {"sha256": binary_hash, "compiler": environment,
                                    "candidate_sha256": _hash(source_path), "probe_sha256": _hash(probe_path)})
    facts["probe_binary_built"] = True
    measured = facts["measurements"]
    for mode in ("writable", "fork_private", "readonly"):
        record = _run([str(executable), mode], output, mode, PROCESS_TIMEOUT_SECONDS)
        result["observations"][mode] = record
        if not _complete(record):
            result["errors"].append(mode + ":EXECUTION_INCOMPLETE")
            continue
        try:
            measurement = json.loads((output / record["stdout"]).read_text(encoding="utf-8"))
            if not isinstance(measurement, dict) or measurement.get("setup_complete") is not True or measurement.get("mode") != mode:
                raise ValueError("missing observer setup/mode")
            measured[mode] = measurement
            if mode == "writable":
                validity["writable_page_operates"] = True
                facts["writable_page_operates"] = measurement["observed"] == 23 and measurement["unmap_status"] == 0
            else:
                reached = measurement["child_before_write"] is True and measurement["child_reaped"] is True
                if mode == "fork_private":
                    validity["fork_preserves_parent_page"] = reached
                    facts["fork_preserves_parent_page"] = (measurement["child_exit"] == 0
                        and measurement["child_after_write"] is True and measurement["child_value"] == 99
                        and measurement["read_before"] == 17 and measurement["parent_after"] == 17
                        and measurement["unmap_status"] == 0)
                else:
                    validity["readonly_write_traps"] = reached
                    facts["readonly_write_traps"] = (measurement["read_before"] == 17
                        and measurement["child_signal"] == signal.SIGSEGV
                        and measurement["child_after_write"] is False
                        and measurement["parent_after"] == 17 and measurement["unmap_status"] == 0)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            result["errors"].append(mode + ":INVALID_OBSERVATION:" + type(exc).__name__)
    facts["target_writes_reached"] = bool(
        measured.get("fork_private", {}).get("child_before_write") is True
        and measured.get("readonly", {}).get("child_before_write") is True)
    validity["target_writes_reached"] = "fork_private" in measured and "readonly" in measured
    unchanged = (_hash(executable) == binary_hash and _hash(candidate) == hashlib.sha256(source_bytes).hexdigest()
                 and _hash(PROBE_SOURCE) == environment["probe_source_sha256"])
    if not unchanged:
        result["errors"].append("EXECUTED_ARTIFACT_OR_OBSERVER_CHANGED")
        validity.update({name: False for name in DOMAIN_FACTS})
    result["execution_complete"] = bool(all(validity.values()) and not result["errors"] and unchanged)
    return _retain(output, result)
