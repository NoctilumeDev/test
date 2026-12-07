"""Real child lifecycles and command-protocol failure boundaries."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest import mock

from yanji import agents, command_adapter, processes


def alive(pid: int) -> bool:
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel.OpenProcess(0x00100000, False, pid)
        if not handle:
            return False
        try:
            return kernel.WaitForSingleObject(handle, 0) == 258
        finally:
            kernel.CloseHandle(handle)
    status = Path(f"/proc/{pid}/stat")
    if status.exists():
        # A terminated descendant can await its new parent's reap; no code runs.
        try:
            return status.read_text().split(")", 1)[1].split()[0] != "Z"
        except (FileNotFoundError, ProcessLookupError):
            # It can disappear between exists/open/read as the kernel reaps it.
            return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


def windows_alias(path: Path) -> Path:
    """Exercise a real 8.3 alias where enabled, otherwise a real case alias."""
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetShortPathNameW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
    kernel.GetShortPathNameW.restype = wintypes.DWORD
    needed = kernel.GetShortPathNameW(str(path), None, 0)
    if not needed:
        raise ctypes.WinError(ctypes.get_last_error())
    buffer = ctypes.create_unicode_buffer(needed)
    if not kernel.GetShortPathNameW(str(path), buffer, needed):
        raise ctypes.WinError(ctypes.get_last_error())
    alias = Path(buffer.value)
    if str(alias).casefold() == str(path).casefold():
        alias = Path(str(path).swapcase())
    if not alias.samefile(path):
        raise AssertionError("Win32 alias must identify the same existing directory")
    return alias


class ProductProcessesTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.workspace = self.root / "candidate"
        self.workspace.mkdir()

    def script(self, name: str, code: str) -> Path:
        path = self.root / name
        path.write_text(code, encoding="utf-8")
        return path

    def assert_dead(self, pid: int):
        deadline = time.monotonic() + 2
        while alive(pid) and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertFalse(alive(pid), f"owned child {pid} survived cleanup")

    @unittest.skipIf(os.name == "nt", "Linux procfs disappearance race")
    def test_process_disappearing_during_procfs_read_is_dead(self):
        for error in (ProcessLookupError(3, "No such process"), FileNotFoundError(2, "No such file")):
            with self.subTest(error=type(error).__name__), mock.patch.object(Path, "exists", return_value=True), \
                    mock.patch.object(Path, "read_text", side_effect=error):
                self.assertFalse(alive(12345))
        # Other inability to inspect must not be silently accepted as death.
        with mock.patch.object(Path, "exists", return_value=True), \
                mock.patch.object(Path, "read_text", side_effect=PermissionError("not readable")), \
                self.assertRaises(PermissionError):
            alive(12345)

    def child_command(self, name="child-launch.py", parent_wait=True):
        path = self.script(name, """import json, os, pathlib, subprocess, sys, time
p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])
pathlib.Path(sys.argv[1]).write_text(str(p.pid))
print(json.dumps({'parent': os.getpid(), 'child': p.pid}), flush=True)
""" + ("time.sleep(30)\n" if parent_wait else ""))
        return [processes.base_python(), str(path), str(self.root / "child.pid")]

    def test_stdin_real_pid_argv_and_logs_are_retained(self):
        code = "import json,os,sys; print(json.dumps({'request':json.load(sys.stdin),'pid':os.getpid(),'arg':sys.argv[1]})); print('diagnostic',file=sys.stderr)"
        payload = {"intent": "hello", "nested": {"n": 7}}
        literal = "a & echo should-not-run ; $()"
        result = processes.run([processes.base_python(), "-c", code, literal], self.workspace,
                               payload, 5, self.root / "run")
        self.assertEqual("COMPLETED", result["status"])
        observed = json.loads(Path(result["stdout"]["path"]).read_text())
        self.assertEqual(payload, observed["request"])
        self.assertEqual(result["pid"], observed["pid"])
        self.assertEqual(literal, observed["arg"])
        self.assertIn("diagnostic", result["stderr"]["preview"])
        self.assertEqual(hashlib.sha256(Path(result["stdout"]["path"]).read_bytes()).hexdigest(),
                         result["stdout"]["sha256"])
        self.assertTrue(result["cleanup"]["complete"])

    def test_timeout_cleans_real_descendant(self):
        result = processes.run(self.child_command(), self.workspace, {}, 1.5, self.root / "timeout")
        self.assertEqual("TIMEOUT", result["status"])
        self.assertTrue(result["cleanup"]["complete"])
        self.assert_dead(int((self.root / "child.pid").read_text()))
        self.assert_dead(result["pid"])

    def test_normal_parent_exit_also_cleans_owned_straggler(self):
        result = processes.run(self.child_command(parent_wait=False), self.workspace, {}, 5,
                               self.root / "normal")
        self.assertEqual("COMPLETED", result["status"])
        self.assertTrue(result["cleanup"]["complete"])
        self.assert_dead(int((self.root / "child.pid").read_text()))

    def test_interrupt_does_not_become_completion_and_reaps_child(self):
        command = self.child_command()
        real_clock = time.monotonic
        sent = False

        def interrupt_after_spawn():
            nonlocal sent
            if not sent and (self.root / "child.pid").exists():
                sent = True
                raise KeyboardInterrupt()
            return real_clock()

        with mock.patch("yanji.processes.time.monotonic", side_effect=interrupt_after_spawn):
            result = processes.run(command, self.workspace, {}, 5, self.root / "cancelled")
        self.assertTrue(sent)
        self.assertEqual("ABORTED", result["status"])
        self.assertTrue(result["cleanup"]["complete"])
        self.assert_dead(int((self.root / "child.pid").read_text()))

    def test_no_reuse_of_output_and_invalid_timeout(self):
        output = self.root / "existing"
        output.mkdir()
        with self.assertRaises(FileExistsError):
            processes.run([processes.base_python()], self.workspace, {}, 1, output)
        for timeout in (0, -1, True, 86401, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                processes.run([processes.base_python()], self.workspace, {}, timeout, self.root / "bad")

    def test_agent_actions_and_self_declared_done(self):
        for index, (response, expected) in enumerate([
            ({"action": "candidate"}, "candidate"),
            ({"action": "ask", "questions": ["Which behavior is intended?"]}, "ask"),
            ({"action": "blocked", "reason": "Missing credential"}, "blocked"),
            ({"action": "done"}, "blocked"),
            ({"action": "candidate", "path": "elsewhere"}, "blocked"),
            ({"action": "ask", "questions": [""]}, "blocked"),
        ]):
            code = "import pathlib,sys; pathlib.Path(sys.argv[1]).write_text(" + repr(json.dumps(response)) + ")"
            result = agents.invoke({"argv": ["{python}", "-c", code, "{response}"], "timeout_seconds": 5},
                                   {"task": "test"}, self.workspace, self.root / f"agent-{index}")
            self.assertEqual(expected, result["action"])

    def test_agent_stdout_is_not_a_response_and_timeout_beats_candidate(self):
        result = agents.invoke({"argv": ["{python}", "-c", "print('{\"action\":\"candidate\"}')"],
                                "timeout_seconds": 5}, {}, self.workspace, self.root / "stdout-only")
        self.assertEqual("blocked", result["action"])
        code = "import pathlib,sys,time; pathlib.Path(sys.argv[1]).write_text('{\"action\":\"candidate\"}'); time.sleep(30)"
        result = agents.invoke({"argv": ["{python}", "-c", code, "{response}"], "timeout_seconds": 1},
                               {}, self.workspace, self.root / "early-response")
        self.assertEqual("blocked", result["action"])
        self.assertEqual("TIMEOUT", result["process"]["status"])


class ProductCommandAdapterTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.candidate = self.root / "candidate"
        self.candidate.mkdir()
        (self.candidate / "value.txt").write_text("4")
        self.pack = self.root / "operator-pack"
        self.pack.mkdir()

    def freeze(self, extra="", validity="{'positive': True, 'count': True}", raw="['readback.txt']"):
        script = self.pack / "verify.py"
        script.write_text("""import json, pathlib, sys
candidate, response, output = map(pathlib.Path, sys.argv[1:])
count = int((candidate / 'value.txt').read_text())
(output / 'readback.txt').write_text(str(count))
document = {'facts': {'positive': count > 0, 'count': count},
            'fact_validity': VALIDITY, 'execution_complete': True,
            'raw_evidence': RAW, 'verdict': 'PASS'}
response.write_text(json.dumps(document))
""".replace("VALIDITY", validity).replace("RAW", raw) + extra, encoding="utf-8")
        spec = {"kind": "command", "pack": str(self.pack),
                "argv": ["{python}", "-B", "{pack}/verify.py", "{candidate}", "{response}", "{output}"],
                "timeout_seconds": 5}
        return command_adapter.freeze(spec, self.root / "frozen")

    def test_frozen_pack_observes_candidate_and_retains_negative_fact(self):
        frozen = self.freeze()
        self.assertTrue(command_adapter.verify(frozen))
        (self.candidate / "value.txt").write_text("-2")
        result = command_adapter.observe(frozen, self.candidate, {"attempt": "fresh"}, self.root / "run")
        self.assertTrue(result["execution_complete"])
        self.assertEqual({"positive": False, "count": -2}, result["facts"])
        self.assertEqual({"positive": True, "count": True}, result["fact_validity"])
        self.assertEqual(hashlib.sha256(b"-2").hexdigest(), result["raw_evidence"][0]["sha256"])
        self.assertNotIn("verdict", result)

    def test_original_pack_script_path_is_not_silently_executed(self):
        script = self.pack / "verify.py"
        script.write_text("print('original copy')")
        spec = {"kind": "command", "pack": str(self.pack),
                "argv": ["{python}", str(script)], "timeout_seconds": 5}
        with self.assertRaisesRegex(ValueError, "frozen pack"):
            command_adapter.freeze(spec, self.root / "wrong")
        spec["argv"].append("{pack}")
        with self.assertRaisesRegex(ValueError, "original pack paths"):
            command_adapter.freeze(spec, self.root / "still-wrong")

    def test_numeric_fact_without_validity_is_incomplete(self):
        result = command_adapter.observe(self.freeze(validity="{'positive': True}"), self.candidate, {}, self.root / "run")
        self.assertFalse(result["execution_complete"])
        self.assertFalse(result["fact_validity"]["count"])
        self.assertTrue(result["fact_validity"]["positive"])

    def test_frozen_pack_drift_before_run_blocks_execution(self):
        frozen = self.freeze()
        (Path(frozen["pack"]["root"]) / "verify.py").write_text("print('changed')")
        result = command_adapter.observe(frozen, self.candidate, {}, self.root / "run")
        self.assertFalse(result["execution_complete"])
        self.assertEqual({}, result["facts"])
        self.assertIsNone(result["process"])

    def test_pack_mutating_itself_after_response_invalidates_observation(self):
        frozen = self.freeze("pathlib.Path(__file__).write_text('changed after producing response')\n")
        result = command_adapter.observe(frozen, self.candidate, {}, self.root / "run")
        self.assertEqual("COMPLETED", result["process"]["status"])
        self.assertFalse(result["execution_complete"])
        self.assertEqual({}, result["facts"])

    def test_raw_evidence_cannot_escape_output(self):
        frozen = self.freeze(raw="['../candidate/value.txt']")
        result = command_adapter.observe(frozen, self.candidate, {}, self.root / "run")
        self.assertFalse(result["execution_complete"])
        self.assertEqual({}, result["facts"])

    def test_valid_response_with_nonzero_exit_is_not_accepted(self):
        frozen = self.freeze("sys.exit(7)\n")
        result = command_adapter.observe(frozen, self.candidate, {}, self.root / "run")
        self.assertEqual("ERROR", result["process"]["status"])
        self.assertFalse(result["execution_complete"])
        self.assertEqual({}, result["facts"])

    def test_candidate_may_not_also_be_authority_pack(self):
        frozen = self.freeze()
        result = command_adapter.observe(frozen, self.pack, {}, self.root / "run")
        self.assertFalse(result["execution_complete"])
        self.assertIsNone(result["process"])

    @unittest.skipUnless(os.name == "nt", "Windows filesystem aliases")
    def test_windows_alias_cannot_make_authority_pack_a_candidate(self):
        frozen = self.freeze()
        # Supplying valid candidate bytes makes an accidentally launched command
        # succeed, so rejection must occur before any process is created.
        (self.pack / "value.txt").write_text("4")
        alias = windows_alias(self.pack)
        self.assertNotEqual(str(alias), str(self.pack))
        result = command_adapter.observe(frozen, alias, {}, self.root / "alias-run")
        self.assertFalse(result["execution_complete"])
        self.assertIsNone(result["process"])
        self.assertIn("separate trees", result["error"])

    @unittest.skipUnless(os.name == "nt", "Windows filesystem aliases")
    def test_windows_alias_cannot_hide_original_pack_argv(self):
        script = self.pack / "verify.py"
        script.write_text("print('original operator copy')")
        alias = windows_alias(self.pack)
        for index, (source, executable_script) in enumerate([
            (alias, script.resolve()), (self.pack.resolve(), alias / script.name),
        ]):
            with self.subTest(pack=str(source), script=str(executable_script)):
                spec = {"kind": "command", "pack": str(source),
                        "argv": ["{python}", str(executable_script), "{pack}"], "timeout_seconds": 5}
                with self.assertRaisesRegex(ValueError, "original pack paths"):
                    command_adapter.freeze(spec, self.root / f"wrong-alias-{index}")

    def test_pass_without_observation_is_incomplete(self):
        frozen = self.freeze("response.write_text('{\"verdict\":\"PASS\"}')\n")
        result = command_adapter.observe(frozen, self.candidate, {}, self.root / "run")
        self.assertFalse(result["execution_complete"])
        self.assertEqual({}, result["facts"])

    def test_response_duplicate_fields_are_rejected(self):
        frozen = self.freeze("response.write_text('{\"facts\":{},\"facts\":{},\"fact_validity\":{},\"execution_complete\":true}')\n")
        result = command_adapter.observe(frozen, self.candidate, {}, self.root / "run")
        self.assertFalse(result["execution_complete"])


if __name__ == "__main__":
    unittest.main()
