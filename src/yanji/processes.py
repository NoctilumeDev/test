"""Owned, finite command execution. This is lifecycle management, not a sandbox.

POSIX commands must keep descendants in the inherited process group. Windows
commands are assigned to a kill-on-close Job Object before their first instruction.
Commands receive JSON on stdin; stdout/stderr are diagnostic files, never verdicts.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time


def base_python() -> str:
    # A Windows venv python.exe can be a redirector, not the real child process.
    return str(Path(getattr(sys, "_base_executable", sys.executable)).resolve(strict=True))


def validate_timeout(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("timeout_seconds must be a finite positive number")
    if not math.isfinite(value) or not 0 < value <= 86400:
        raise ValueError("timeout_seconds must be finite, positive and at most 86400")
    return float(value)


def validate_argv(argv: object) -> list[str]:
    if not isinstance(argv, list) or not argv or any(
        not isinstance(part, str) or "\x00" in part for part in argv
    ) or not argv[0]:
        raise ValueError("argv must be a nonempty array of strings without NUL")
    return list(argv)


def resolve_executable(value: str) -> str:
    selected = Path(value)
    if not selected.is_absolute():
        found = shutil.which(value)
        if found is None:
            raise ValueError("command executable is unavailable: " + value)
        selected = Path(found)
    selected = selected.resolve(strict=True)
    if not selected.is_file():
        raise ValueError("command executable is not a regular file")
    return str(selected)


def expand_argv(argv: list[str], values: dict[str, str]) -> list[str]:
    result = validate_argv(argv)
    # Literal token substitution does not interpret braces in ordinary arguments.
    for token, value in values.items():
        result = [part.replace("{" + token + "}", value) for part in result]
    return result


def write_json(path: Path, value: object) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")


def read_json_object(path: Path) -> dict:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 4 * 1024 * 1024:
        raise ValueError("response must be an ordinary JSON file of at most 4 MiB")
    if getattr(path.lstat(), "st_file_attributes", 0) & 0x400:
        raise ValueError("response cannot be a reparse point")

    def pairs(items: list[tuple[str, object]]) -> dict:
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate JSON field: " + key)
            result[key] = value
        return result

    def constant(value: str) -> object:
        raise ValueError("nonfinite JSON value: " + value)

    value = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=pairs,
                       parse_constant=constant)
    if not isinstance(value, dict):
        raise ValueError("response must be a JSON object")
    return value


def _stream_record(path: Path) -> dict:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        preview = stream.read(2048)
        digest.update(preview)
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return {"path": str(path), "sha256": digest.hexdigest(), "bytes": path.stat().st_size,
            "preview": preview.decode("utf-8", errors="replace")}


def _posix(argv: list[str], cwd: Path, streams: list, timeout: float, record: dict) -> None:
    if not hasattr(os, "waitid") or not hasattr(os, "WNOWAIT"):
        raise RuntimeError("owned POSIX execution requires waitid(WNOWAIT)")
    child = None
    try:
        child = subprocess.Popen(argv, cwd=cwd, stdin=streams[0], stdout=streams[1],
                                 stderr=streams[2], shell=False, start_new_session=True)
        record["pid"] = child.pid
        deadline = time.monotonic() + timeout
        while True:
            # Observe exit without reaping: the leader still reserves PID/PGID.
            ended = os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
            if ended is not None:
                record["status"] = "COMPLETED"
                break
            if time.monotonic() >= deadline:
                record["status"] = "TIMEOUT"
                record["reason"] = "command timeout expired"
                break
            time.sleep(min(0.02, max(0, deadline - time.monotonic())))
    except (KeyboardInterrupt, SystemExit) as exc:
        record.update(status="ABORTED", reason=type(exc).__name__)
    except Exception as exc:
        record.update(status="ERROR", reason=f"{type(exc).__name__}: {exc}")
    finally:
        cleanup = record["cleanup"]
        cleanup["scope"] = "inherited POSIX process group; detached sessions excluded"
        if child is not None:
            try:
                # Never signal this numeric group after wait/poll has reaped its
                # leader. Killing here also stops stragglers after normal exit.
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                    cleanup["group_termination_requested"] = True
                except ProcessLookupError:
                    cleanup["group_termination_requested"] = False
                record["returncode"] = child.wait(timeout=5)
                cleanup.update(complete=True, direct_child_reaped=True)
            except BaseException as exc:
                cleanup.update(complete=False, error=f"{type(exc).__name__}: {exc}")
        else:
            cleanup.update(complete=True, direct_child_reaped=False)


def _windows(argv: list[str], cwd: Path, streams: list, timeout: float, record: dict) -> None:
    """Use documented Win32 handles; assign the suspended root before resume."""
    import ctypes
    from ctypes import wintypes as w
    import msvcrt

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    size_t = ctypes.c_size_t

    class StartupInfo(ctypes.Structure):
        _fields_ = [("cb", w.DWORD), ("lpReserved", w.LPWSTR), ("lpDesktop", w.LPWSTR),
                    ("lpTitle", w.LPWSTR), ("dwX", w.DWORD), ("dwY", w.DWORD),
                    ("dwXSize", w.DWORD), ("dwYSize", w.DWORD), ("dwXCountChars", w.DWORD),
                    ("dwYCountChars", w.DWORD), ("dwFillAttribute", w.DWORD),
                    ("dwFlags", w.DWORD), ("wShowWindow", w.WORD), ("cbReserved2", w.WORD),
                    ("lpReserved2", ctypes.POINTER(w.BYTE)), ("hStdInput", w.HANDLE),
                    ("hStdOutput", w.HANDLE), ("hStdError", w.HANDLE)]

    class ProcessInfo(ctypes.Structure):
        _fields_ = [("hProcess", w.HANDLE), ("hThread", w.HANDLE),
                    ("dwProcessId", w.DWORD), ("dwThreadId", w.DWORD)]

    class BasicLimit(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong),
                    ("PerJobUserTimeLimit", ctypes.c_longlong), ("LimitFlags", w.DWORD),
                    ("MinimumWorkingSetSize", size_t), ("MaximumWorkingSetSize", size_t),
                    ("ActiveProcessLimit", w.DWORD), ("Affinity", size_t),
                    ("PriorityClass", w.DWORD), ("SchedulingClass", w.DWORD)]

    class IoCounters(ctypes.Structure):
        _fields_ = [(name, ctypes.c_ulonglong) for name in
                    ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                     "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

    class ExtendedLimit(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", BasicLimit), ("IoInfo", IoCounters),
                    ("ProcessMemoryLimit", size_t), ("JobMemoryLimit", size_t),
                    ("PeakProcessMemoryUsed", size_t), ("PeakJobMemoryUsed", size_t)]

    class Accounting(ctypes.Structure):
        _fields_ = [(name, ctypes.c_longlong) for name in
                    ("TotalUserTime", "TotalKernelTime", "ThisPeriodTotalUserTime",
                     "ThisPeriodTotalKernelTime")] + [(name, w.DWORD) for name in
                    ("TotalPageFaultCount", "TotalProcesses", "ActiveProcesses",
                     "TotalTerminatedProcesses")]

    signatures = {
        "CreateJobObjectW": ([ctypes.c_void_p, w.LPCWSTR], w.HANDLE),
        "SetInformationJobObject": ([w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD], w.BOOL),
        "QueryInformationJobObject": ([w.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                        w.DWORD, ctypes.c_void_p], w.BOOL),
        "CreateProcessW": ([w.LPCWSTR, w.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, w.BOOL,
                            w.DWORD, ctypes.c_void_p, w.LPCWSTR,
                            ctypes.POINTER(StartupInfo), ctypes.POINTER(ProcessInfo)], w.BOOL),
        "AssignProcessToJobObject": ([w.HANDLE, w.HANDLE], w.BOOL),
        "ResumeThread": ([w.HANDLE], w.DWORD),
        "WaitForSingleObject": ([w.HANDLE, w.DWORD], w.DWORD),
        "GetExitCodeProcess": ([w.HANDLE, ctypes.POINTER(w.DWORD)], w.BOOL),
        "TerminateJobObject": ([w.HANDLE, w.UINT], w.BOOL),
        "TerminateProcess": ([w.HANDLE, w.UINT], w.BOOL),
        "CloseHandle": ([w.HANDLE], w.BOOL),
    }
    for name, (arguments, result) in signatures.items():
        function = getattr(kernel, name)
        function.argtypes, function.restype = arguments, result

    def check(value: object) -> None:
        if not value:
            raise ctypes.WinError(ctypes.get_last_error())

    job = None
    process = ProcessInfo()
    assigned = False
    cleanup = record["cleanup"]
    cleanup["scope"] = "Windows Job Object, assigned before resume"
    handles = [msvcrt.get_osfhandle(stream.fileno()) for stream in streams]
    try:
        job = kernel.CreateJobObjectW(None, None)
        check(job)
        limits = ExtendedLimit()
        limits.BasicLimitInformation.LimitFlags = 0x2000  # KILL_ON_JOB_CLOSE
        check(kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)))
        startup = StartupInfo()
        startup.cb, startup.dwFlags = ctypes.sizeof(startup), 0x100  # USESTDHANDLES
        startup.hStdInput, startup.hStdOutput, startup.hStdError = handles
        try:
            for handle in handles:
                os.set_handle_inheritable(handle, True)
            command = ctypes.create_unicode_buffer(subprocess.list2cmdline(argv))
            check(kernel.CreateProcessW(argv[0], command, None, None, True,
                                        0x00000004 | 0x08000000, None, str(cwd),
                                        ctypes.byref(startup), ctypes.byref(process)))
        finally:
            for handle in handles:
                os.set_handle_inheritable(handle, False)
        record["pid"] = int(process.dwProcessId)
        check(kernel.AssignProcessToJobObject(job, process.hProcess))
        assigned = True
        if kernel.ResumeThread(process.hThread) == 0xFFFFFFFF:
            raise ctypes.WinError(ctypes.get_last_error())
        deadline = time.monotonic() + timeout
        while True:
            waited = kernel.WaitForSingleObject(process.hProcess, 20)
            if waited == 0:
                record["status"] = "COMPLETED"
                break
            if waited != 258:
                raise ctypes.WinError(ctypes.get_last_error())
            if time.monotonic() >= deadline:
                record.update(status="TIMEOUT", reason="command timeout expired")
                break
    except (KeyboardInterrupt, SystemExit) as exc:
        record.update(status="ABORTED", reason=type(exc).__name__)
    except Exception as exc:
        record.update(status="ERROR", reason=f"{type(exc).__name__}: {exc}")
    finally:
        try:
            if process.hProcess:
                if assigned:
                    accounting = Accounting()
                    check(kernel.QueryInformationJobObject(job, 1, ctypes.byref(accounting),
                                                           ctypes.sizeof(accounting), None))
                    cleanup["total_processes"] = int(accounting.TotalProcesses)
                    if accounting.ActiveProcesses:
                        check(kernel.TerminateJobObject(job, 1))
                        cleanup["job_termination_requested"] = True
                    deadline = time.monotonic() + 5
                    while True:
                        check(kernel.QueryInformationJobObject(job, 1, ctypes.byref(accounting),
                                                               ctypes.sizeof(accounting), None))
                        if not accounting.ActiveProcesses or time.monotonic() >= deadline:
                            break
                        time.sleep(0.01)
                    cleanup["active_processes"] = int(accounting.ActiveProcesses)
                    cleanup["complete"] = accounting.ActiveProcesses == 0
                else:
                    check(kernel.TerminateProcess(process.hProcess, 1))
                    cleanup["complete"] = True
                waited = kernel.WaitForSingleObject(process.hProcess, 5000)
                cleanup["direct_child_reaped"] = waited == 0
                cleanup["complete"] = cleanup["complete"] and waited == 0
                code = w.DWORD()
                check(kernel.GetExitCodeProcess(process.hProcess, ctypes.byref(code)))
                record["returncode"] = int(code.value)
            else:
                cleanup.update(complete=True, direct_child_reaped=False)
        except BaseException as exc:
            cleanup.update(complete=False, error=f"{type(exc).__name__}: {exc}")
        finally:
            for handle in (process.hThread, process.hProcess, job):
                if handle and not kernel.CloseHandle(handle):
                    cleanup.update(complete=False, error="CloseHandle failed")


def run(argv: list[str], cwd: Path, stdin_json: dict, timeout: float, output_dir: Path) -> dict:
    """Run once in a fresh log directory; successful exit is not acceptance."""
    command = validate_argv(argv)
    timeout = validate_timeout(timeout)
    if not isinstance(stdin_json, dict):
        raise ValueError("stdin_json must be one JSON object")
    cwd = Path(cwd).resolve(strict=True)
    if not cwd.is_dir():
        raise ValueError("cwd must be a directory")
    output = Path(output_dir).absolute()
    output.mkdir(parents=True, exist_ok=False)
    output = output.resolve(strict=True)
    write_json(output / "stdin.json", stdin_json)
    record = {"status": "ERROR", "argv": command, "cwd": str(cwd), "pid": None,
              "returncode": None, "timeout_seconds": timeout, "reason": "",
              "cleanup": {"complete": False}}
    start = time.monotonic()
    with (output / "stdin.json").open("rb") as stdin, \
         (output / "stdout.log").open("xb") as stdout, \
         (output / "stderr.log").open("xb") as stderr:
        try:
            command[0] = resolve_executable(command[0])
            (_windows if os.name == "nt" else _posix)(command, cwd, [stdin, stdout, stderr],
                                                       timeout, record)
        except (KeyboardInterrupt, SystemExit) as exc:
            record.update(status="ABORTED", reason=type(exc).__name__)
        except Exception as exc:
            record.update(status="ERROR", reason=f"{type(exc).__name__}: {exc}")
    if record["status"] == "COMPLETED" and (record["returncode"] != 0 or
                                             not record["cleanup"]["complete"]):
        record.update(status="ERROR", reason="command failed or ownership cleanup incomplete")
    record["elapsed_ms"] = round((time.monotonic() - start) * 1000)
    record["stdout"], record["stderr"] = _stream_record(output / "stdout.log"), _stream_record(output / "stderr.log")
    write_json(output / "process.json", record)
    return record
