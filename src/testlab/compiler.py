"""Finite u8 IR optimization experiment through real GCC and native processes.

The independent oracle interprets the original IR using Python integers modulo
256. A trusted, bounded emitter lowers both original and candidate IR to C11.
This does not prove GCC, a general compiler, or any input outside the frozen set.
GCC's driver is hashed. Its installed cc1/as/ld, headers and runtime libraries
remain trusted toolchain components; this is not full toolchain attestation.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import signal
import subprocess
import sys


candidate_suffix = ".py"
# Resolve the installed compiler on every platform; absence remains explicit in
# identity() and prevents observation rather than relying on one machine's drive.
GCC = Path(shutil.which("gcc") or "/missing/gcc").resolve()
INCREMENTS = (1, 2, 127, 128, 255)
COMPILER_TIMEOUT_SECONDS = 30
OPTIMIZER_TIMEOUT_SECONDS = 10
PROGRAM_TIMEOUT_SECONDS = 10
C_FLAGS = ("-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-pedantic")
PROPERTIES = ("baseline_matches_oracle", "candidate_compiles", "semantics_preserved", "boundary_cases_preserved")
REMOVED_ENV = ("GCC_EXEC_PREFIX", "COMPILER_PATH", "LIBRARY_PATH", "CPATH", "C_INCLUDE_PATH", "CPLUS_INCLUDE_PATH")


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write(path: Path, value: object) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, sort_keys=True, indent=2)
        stream.write("\n")


def _environment() -> dict[str, str]:
    env = os.environ.copy()
    for name in REMOVED_ENV:
        env.pop(name, None)
    env.update(LANG="C", LC_ALL="C", PATH=str(GCC.parent) + os.pathsep + env.get("PATH", ""))
    return env


def identity() -> dict:
    """Stable JSON identity: no timestamps or floating-point values."""
    result = {"domain": "compiler", "observer_sha256": _hash(Path(__file__)),
              "python_version": platform.python_version(), "python_sha256": _hash(Path(sys.executable)),
              "gcc_path": str(GCC.resolve()), "gcc_available": GCC.is_file(),
              "gcc_sha256": _hash(GCC) if GCC.is_file() else "MISSING",
              "gcc_version": "UNAVAILABLE", "flags": list(C_FLAGS),
              "toolchain_boundary": "Driver bound; installed cc1/as/ld, headers and runtime libraries trusted",
              "environment": {"os": os.name, "machine": platform.machine(), "platform": platform.platform(),
                              "LANG": "C", "LC_ALL": "C", "PATH": _environment()["PATH"],
                              "removed_variables": list(REMOVED_ENV)}}
    if result["gcc_available"]:
        try:
            completed = subprocess.run([str(GCC), "--version"], capture_output=True, timeout=10,
                                       env=_environment(), creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            result["gcc_version"] = completed.stdout.decode("utf-8", errors="replace").strip()
            result["gcc_available"] = completed.returncode == 0
        except (OSError, subprocess.TimeoutExpired) as error:
            result["gcc_available"] = False
            result["gcc_version"] = type(error).__name__
    return result


def source_program() -> dict:
    return {"schema": "testlab-u8-ir/v1", "expressions": [
        {"id": f"increment-{k}", "expr": {"op": "gt", "left": {
            "op": "add8", "left": {"op": "x"}, "right": {"op": "u8", "value": k}},
            "right": {"op": "x"}}} for k in INCREMENTS]}


def _oracle(node: dict, x: int) -> int:
    """Original-IR semantics, independent of emitted C and candidate output."""
    op = node["op"]
    if op == "x":
        return x
    if op in ("u8", "bool"):
        return int(node["value"])
    left, right = _oracle(node["left"], x), _oracle(node["right"], x)
    if op == "add8":
        return (left + right) % 256
    if op == "gt":
        return int(left > right)
    if op == "lt":
        return int(left < right)
    raise ValueError("unsupported oracle operation")


def _expression(node: object, depth: int = 0) -> tuple[str, str]:
    if not isinstance(node, dict) or depth > 16:
        raise ValueError("malformed or excessively deep IR")
    op = node.get("op")
    if op == "x" and set(node) == {"op"}:
        return "u8", "x"
    if op in ("u8", "bool") and set(node) == {"op", "value"}:
        value = node["value"]
        if op == "u8" and type(value) is int and 0 <= value <= 255:
            return "u8", f"((uint8_t){value}u)"
        if op == "bool" and type(value) is bool:
            return "bool", "1" if value else "0"
        raise ValueError("IR constant outside its declared type")
    if op not in ("add8", "gt", "lt") or set(node) != {"op", "left", "right"}:
        raise ValueError("unknown IR operation or fields")
    lt, left = _expression(node["left"], depth + 1)
    rt, right = _expression(node["right"], depth + 1)
    if lt != "u8" or rt != "u8":
        raise ValueError("binary operation requires two u8 operands")
    if op == "add8":
        # Unsigned conversion is modulo 256; the addition itself is <= 510.
        # C11 draft N1570 6.3.1.3p2, not signed-overflow assumptions.
        return "u8", f"((uint8_t)((unsigned int)({left}) + (unsigned int)({right})))"
    return "bool", f"(({left}) {'>' if op == 'gt' else '<'} ({right}))"


def emit_c(program: object) -> str:
    if not isinstance(program, dict) or set(program) != {"schema", "expressions"} or program["schema"] != "testlab-u8-ir/v1":
        raise ValueError("invalid IR program envelope")
    expressions = program["expressions"]
    if not isinstance(expressions, list) or len(expressions) != len(INCREMENTS):
        raise ValueError("IR program changed the frozen expression set")
    lines = ["#include <stdint.h>", "#include <stdio.h>",
             '_Static_assert(UINT8_MAX == 255, "requires exact unsigned 8-bit integers");']
    for i, (row, k) in enumerate(zip(expressions, INCREMENTS)):
        if not isinstance(row, dict) or set(row) != {"id", "expr"} or row["id"] != f"increment-{k}":
            raise ValueError("IR expression identity changed")
        kind, code = _expression(row["expr"])
        if kind != "bool":
            raise ValueError("observable result must be Boolean")
        lines.append(f"static int eval_{i}(uint8_t x) {{ (void)x; return {code}; }}")
    lines.append("int main(void) {")
    for i in range(len(INCREMENTS)):
        lines.append(f'  for (unsigned int x = 0; x < 256u; ++x) printf("{i},%u,%d\\n", x, eval_{i}((uint8_t)x));')
    lines.extend(["  return 0;", "}", ""])
    return "\n".join(lines)


def _run(command: list[str], output: Path, label: str, timeout: int) -> dict:
    executable = Path(command[0]).resolve()
    record = {"label": label, "command": command, "stdout": label + ".stdout.txt",
              "stderr": label + ".stderr.txt", "timeout_seconds": timeout,
              "returncode": None, "timed_out": False, "launch_error": None, "reaped": False,
              "executable": {"path": str(executable), "sha256_before": None,
                             "sha256_after": None, "unchanged": False}}
    process = None
    try:
        with (output / record["stdout"]).open("xb") as stdout, (output / record["stderr"]).open("xb") as stderr:
            try:
                record["executable"]["sha256_before"] = _hash(executable)
                process = subprocess.Popen(command, cwd=output, stdin=subprocess.DEVNULL,
                    stdout=stdout, stderr=stderr, env=_environment(),
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                    start_new_session=os.name != "nt")
                record["pid"] = process.pid
                try:
                    record["returncode"] = process.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    record["timed_out"] = True
            except OSError as error:
                record["launch_error"] = repr(error)
            finally:
                if process is not None:
                    if process.poll() is None:
                        if os.name == "nt":
                            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                           creationflags=subprocess.CREATE_NO_WINDOW, timeout=10)
                        else:
                            os.killpg(process.pid, signal.SIGKILL)
                        if process.poll() is None:
                            process.kill()
                    record["returncode"] = process.wait(timeout=10)
                    record["reaped"] = True
    finally:
        try:
            record["executable"]["sha256_after"] = _hash(executable)
        except OSError as error:
            record["executable"]["readback_error"] = repr(error)
        binding = record["executable"]
        binding["unchanged"] = bool(binding["sha256_before"] and binding["sha256_before"] == binding["sha256_after"])
        _write(output / (label + ".process.json"), record)
    return record


def _completed(record: dict) -> bool:
    return bool(record["reaped"] and record["launch_error"] is None and not record["timed_out"]
                and record["executable"]["unchanged"])


def _table(path: Path) -> dict[tuple[int, int], int]:
    result = {}
    for line in path.read_text(encoding="ascii").splitlines():
        values = line.split(",")
        if len(values) != 3:
            raise ValueError("malformed native execution row")
        i, x, value = map(int, values)
        if not (0 <= i < len(INCREMENTS) and 0 <= x < 256 and value in (0, 1)) or (i, x) in result:
            raise ValueError("out-of-domain or repeated native execution row")
        result[i, x] = value
    if len(result) != 256 * len(INCREMENTS):
        raise ValueError("native execution did not cover the complete frozen domain")
    return result


def observe(candidate: Path, output: Path) -> dict:
    candidate, output = Path(candidate).resolve(strict=True), Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    initial_hash = _hash(candidate)
    tools = identity()
    facts = {key: False for key in PROPERTIES}
    facts["measurements"] = {"domain_size": 256 * len(INCREMENTS), "checked_cases": 0, "mismatch_count": 0}
    validity = {key: False for key in PROPERTIES}
    records, errors, mismatches = [], [], []
    complete = False
    original = source_program()
    expected = {(i, x): _oracle(row["expr"], x) for i, row in enumerate(original["expressions"]) for x in range(256)}
    _write(output / "request.json", {"candidate_sha256": initial_hash, "tools": tools,
                                    "domain": {"x_min": 0, "x_max": 255, "increments": list(INCREMENTS)}})
    _write(output / "source-ir.json", original)
    _write(output / "oracle.json", [{"expression": i, "x": x, "expected": value} for (i, x), value in expected.items()])

    def run(label: str, command: list[str], timeout: int) -> dict:
        record = _run(command, output, label, timeout)
        records.append(record)
        return record

    def build(label: str, program: dict) -> tuple[dict, Path]:
        source, binary = output / (label + ".c"), output / (label + (".exe" if os.name == "nt" else ".bin"))
        source.write_text(emit_c(program), encoding="ascii", newline="\n")
        record = run(label + "-compile", [str(GCC), *C_FLAGS, str(source), "-o", str(binary)], COMPILER_TIMEOUT_SECONDS)
        return record, binary

    try:
        if not tools["gcc_available"]:
            raise RuntimeError("compiler unavailable: experiment not executed")
        baseline_build, baseline_binary = build("baseline", original)
        if not _completed(baseline_build) or baseline_build["returncode"] != 0 or not baseline_binary.is_file():
            raise RuntimeError("trusted source baseline could not be compiled")
        baseline_run = run("baseline-run", [str(baseline_binary)], PROGRAM_TIMEOUT_SECONDS)
        if not _completed(baseline_run) or baseline_run["returncode"] != 0:
            raise RuntimeError("trusted source baseline did not complete")
        baseline_table = _table(output / baseline_run["stdout"])
        validity["baseline_matches_oracle"] = True
        facts["baseline_matches_oracle"] = baseline_table == expected
        if not facts["baseline_matches_oracle"]:
            raise RuntimeError("baseline/oracle disagreement: candidate judgment is inadmissible")
        transformed = output / "optimized-ir.json"
        optimizer = run("optimizer", [sys.executable, "-I", str(candidate), "--input", str(output / "source-ir.json"),
                                      "--output", str(transformed)], OPTIMIZER_TIMEOUT_SECONDS)
        if not _completed(optimizer):
            raise RuntimeError("optimizer did not complete: no candidate correctness judgment")
        if optimizer["returncode"] != 0:
            validity["candidate_compiles"] = True
            raise ValueError("candidate optimizer rejected its valid frozen input")
        if not transformed.is_file():
            raise RuntimeError("missing optimized IR: evidence is incomplete")
        if transformed.stat().st_size > 65536:
            validity["candidate_compiles"] = True
            raise ValueError("candidate IR exceeds the bounded representation")
        try:
            optimized = json.loads(transformed.read_text(encoding="utf-8"))
            emit_c(optimized)
        except (ValueError, UnicodeError):
            validity["candidate_compiles"] = True
            raise
        optimized_build, optimized_binary = build("optimized", optimized)
        if not _completed(optimized_build):
            raise RuntimeError("compiler did not complete on candidate output")
        validity["candidate_compiles"] = True
        facts["candidate_compiles"] = optimized_build["returncode"] == 0 and optimized_binary.is_file()
        if not facts["candidate_compiles"]:
            if optimized_build["returncode"] == 0:
                validity["candidate_compiles"] = False
                raise RuntimeError("compiler reported success but retained executable is missing")
            raise ValueError("gcc rejected candidate output after the baseline succeeded")
        optimized_run = run("optimized-run", [str(optimized_binary)], PROGRAM_TIMEOUT_SECONDS)
        if not _completed(optimized_run) or optimized_run["returncode"] != 0:
            raise RuntimeError("optimized execution did not complete")
        actual = _table(output / optimized_run["stdout"])
        mismatches = [{"expression": i, "increment": INCREMENTS[i], "x": x,
                       "expected": expected[i, x], "baseline": baseline_table[i, x], "actual": value}
                      for (i, x), value in actual.items() if value != expected[i, x]]
        boundary_keys = {(i, x) for i, k in enumerate(INCREMENTS)
                         for x in {0, 1, 127, 128, 254, 255, 255-k, 256-k} if 0 <= x <= 255}
        facts["semantics_preserved"] = not mismatches
        facts["boundary_cases_preserved"] = all(actual[key] == expected[key] for key in boundary_keys)
        validity["semantics_preserved"] = validity["boundary_cases_preserved"] = True
        facts["measurements"].update(checked_cases=len(actual), mismatch_count=len(mismatches), boundary_cases=len(boundary_keys))
        _write(output / "comparison.json", {"mismatches": mismatches, "domain_exhausted": True,
            "checks": [{"expression": i, "x": x, "expected": expected[i, x], "baseline": baseline_table[i, x], "actual": value}
                       for (i, x), value in actual.items()]})
        complete = True
    except Exception as error:
        errors.append({"type": type(error).__name__, "message": str(error)})
    finally:
        bindings = []
        for record in records:
            if record["label"] not in ("baseline-run", "optimized-run"):
                continue
            binding = dict(record["executable"])
            binding["label"] = record["label"]
            try:
                binding["sha256_retained"] = _hash(Path(binding["path"]))
            except OSError as error:
                binding["sha256_retained"] = None
                binding["retention_error"] = repr(error)
            binding["retained_matches_execution"] = bool(binding["unchanged"] and
                binding["sha256_retained"] == binding["sha256_before"])
            bindings.append(binding)
        if any(not binding["retained_matches_execution"] for binding in bindings):
            complete = False
            validity = {key: False for key in PROPERTIES}
            errors.append({"type": "ExecutedArtifactChanged", "message": "native executable differs before/after execution or at retention"})
        _write(output / "execution-bindings.json", bindings)
        if _hash(candidate) != initial_hash:
            complete = False
            validity = {key: False for key in PROPERTIES}
            errors.append({"type": "IdentityChanged", "message": "candidate changed during observation"})
        _write(output / "runs.json", records)
        _write(output / "errors.json", errors)
        artifacts = [{"path": p.relative_to(output).as_posix(), "bytes": p.stat().st_size, "sha256": _hash(p)}
                     for p in sorted(output.rglob("*")) if p.is_file()]
        _write(output / "manifest.json", {"candidate_sha256": initial_hash, "artifacts": artifacts})
        result = {"facts": facts, "fact_validity": validity, "execution_complete": complete,
                  "observations": {"manifest": "manifest.json", "runs": "runs.json", "errors": "errors.json",
                                   "source_ir": "source-ir.json", "oracle": "oracle.json",
                                   "execution_bindings": "execution-bindings.json"}}
        _write(output / "result.json", result)
    return result
