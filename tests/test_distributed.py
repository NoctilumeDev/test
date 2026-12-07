from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import uuid
import venv

from testlab.distributed import _spawn_interpreter, _start, _stop, identity, observe


ROOT = Path(__file__).resolve().parents[1]


class DistributedObserverTests(unittest.TestCase):
    @contextmanager
    def retained_directory(self):
        """Keep failed observations before TemporaryDirectory removes them."""
        with tempfile.TemporaryDirectory() as directory:
            try:
                yield directory
            except BaseException:
                output = Path(directory) / "observation"
                if output.is_dir():
                    target = ROOT / "runs/test-failures" / (self._testMethodName + "-" + uuid.uuid4().hex)
                    try:
                        shutil.copytree(output, target)
                        print("Retained failed distributed observation: " + str(target), file=sys.stderr)
                    except OSError as exc:
                        print("Failed to retain distributed observation: " + repr(exc), file=sys.stderr)
                raise

    def completion_details(self, result, output):
        errors = output / "errors.json"
        return json.dumps({"execution_complete": result.get("execution_complete", result.get("complete")),
                           "validity": result.get("fact_validity", result.get("validity")),
                           "errors": json.loads(errors.read_text(encoding="utf-8")) if errors.is_file() else []},
                          ensure_ascii=False)

    @unittest.skipUnless(os.name == "nt", "Windows venv redirector regression")
    def test_windows_venv_observer_spawns_and_reaps_the_actual_service_pids(self):
        with self.retained_directory() as directory:
            root = Path(directory)
            environment = root / "venv"
            venv.EnvBuilder(with_pip=False).create(environment)
            venv_python = environment / "Scripts/python.exe"
            output = root / "observation"
            script = (
                "import json,sys\n"
                "from pathlib import Path\n"
                "sys.path.insert(0,sys.argv[1])\n"
                "from testlab.distributed import identity,observe\n"
                "assert sys.prefix != sys.base_prefix\n"
                "result=observe(Path(sys.argv[2]),Path(sys.argv[3]))\n"
                "print(json.dumps({'identity':identity(),'executable':sys.executable,"
                "'complete':result['execution_complete'],'validity':result['fact_validity'],"
                "'facts':{k:v for k,v in result['facts'].items() if k!='measurements'}}))\n"
            )
            completed = subprocess.run(
                [str(venv_python), "-I", "-c", script, str(ROOT / "src"),
                 str(ROOT / "experiments/distributed/candidate_fixed.py"), str(output)],
                capture_output=True, text=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            result = json.loads(completed.stdout)
            self.assertTrue(result["complete"], self.completion_details(result, output))
            self.assertTrue(all(result["validity"].values()))
            self.assertTrue(all(result["facts"].values()))
            spawn = Path(result["identity"]["spawn_python_path"])
            self.assertNotEqual(spawn, Path(result["executable"]).resolve())
            processes = json.loads((output / "processes.json").read_text(encoding="utf-8"))
            self.assertEqual(len(processes), 10)
            for process in processes:
                self.assertTrue(process["reaped"])
                self.assertEqual(Path(process["command"][0]), spawn)
                ready_file = Path(process["command"][process["command"].index("--ready-file") + 1])
                self.assertEqual(json.loads(ready_file.read_text())["pid"], process["pid"])

    def test_compensating_final_state_cannot_erase_observed_duplicate_credit(self):
        with self.retained_directory() as directory:
            output = Path(directory) / "observation"
            result = observe(ROOT / "experiments/distributed/candidate_compensating.py", output)
            self.assertTrue(result["execution_complete"], self.completion_details(result, output))
            self.assertTrue(all(result["fact_validity"].values()))
            self.assertTrue(result["facts"]["normal_closed_loop"])
            self.assertFalse(result["facts"]["lost_response_idempotent"])
            self.assertFalse(result["facts"]["crash_restart_closed_loop"])
            observation = json.loads((output / "crash_restart/observation.json").read_text(encoding="utf-8"))
            self.assertEqual(observation["snapshots"]["after_first"]["receiver"]["balances"], [[1, 250]])
            self.assertEqual(len(observation["snapshots"]["after_first"]["receiver"]["transfers"]), 2)
            self.assertEqual(observation["snapshots"]["after_cleanup"]["receiver"]["balances"], [[1, 125]])
            self.assertEqual(len(observation["snapshots"]["after_cleanup"]["receiver"]["transfers"]), 1)
            self.assertFalse(observation["checkpoint_consistency"]["after_first"])
            self.assertFalse(observation["checkpoint_consistency"]["after_restart_before_retry"])
            self.assertTrue(observation["checkpoint_consistency"]["after_cleanup"])

    def test_fixed_candidate_closes_all_three_real_http_scenarios(self):
        with self.retained_directory() as directory:
            output = Path(directory) / "observation"
            result = observe(ROOT / "experiments/distributed/candidate_fixed.py", output)
            self.assertTrue(result["execution_complete"], self.completion_details(result, output))
            self.assertTrue(all(result["fact_validity"].values()))
            for name in ("normal_closed_loop", "lost_response_idempotent", "crash_restart_closed_loop"):
                self.assertTrue(result["facts"][name], name)
            measurements = result["facts"]["measurements"]["crash_restart"]
            self.assertEqual(measurements["sender"]["balances"], [[1, 875]])
            self.assertEqual(measurements["receiver"]["balances"], [[1, 125]])
            self.assertEqual(len(measurements["sender"]["transfers"]), 1)
            self.assertEqual(len(measurements["receiver"]["transfers"]), 1)
            self.assertEqual(measurements["sender"]["transfers"][0]["state"], "SETTLED")
            processes = json.loads((output / "processes.json").read_text(encoding="utf-8"))
            self.assertEqual(len(processes), 10)
            self.assertTrue(all(record["reaped"] for record in processes))

    def test_real_two_service_retry_and_restart_expose_the_broken_candidate(self):
        with self.retained_directory() as directory:
            output = Path(directory) / "observation"
            result = observe(ROOT / "experiments/distributed/candidate.py", output)
            self.assertTrue(result["execution_complete"], self.completion_details(result, output))
            self.assertTrue(all(result["fact_validity"].values()))
            self.assertTrue(result["facts"]["normal_closed_loop"])
            self.assertFalse(result["facts"]["lost_response_idempotent"])
            self.assertFalse(result["facts"]["crash_restart_closed_loop"])
            measured = result["facts"]["measurements"]["crash_restart"]
            self.assertEqual(measured["sender"]["balances"], [[1, 750]])
            self.assertEqual(measured["receiver"]["balances"], [[1, 250]])
            self.assertEqual(len(measured["receiver"]["transfers"]), 2)
            processes = json.loads((output / "processes.json").read_text(encoding="utf-8"))
            self.assertEqual(len(processes), 10)
            self.assertTrue(all(record["reaped"] for record in processes))
            observation = json.loads((output / "crash_restart/observation.json").read_text(encoding="utf-8"))
            self.assertTrue(observation["crash_observed"])
            self.assertTrue(observation["committed_before_retry"])
            self.assertEqual(sum(event["phase"] == "RESPONSE_DROPPED_AFTER_UPSTREAM_RESPONSE"
                                 for event in observation["proxy_events"]), 1)

    def test_startup_timeout_is_unknown_not_a_fabricated_property_failure(self):
        with self.retained_directory() as directory:
            candidate = Path(directory) / "hanging.py"
            candidate.write_text("import time\ntime.sleep(30)\n", encoding="utf-8")
            output = Path(directory) / "observation"
            with patch("testlab.distributed.READY_TIMEOUT_SECONDS", 0.1):
                result = observe(candidate, output)
            self.assertFalse(result["execution_complete"])
            self.assertFalse(any(result["fact_validity"].values()))
            self.assertEqual(set(result["facts"]), {"measurements"})
            errors = json.loads((output / "errors.json").read_text(encoding="utf-8"))
            self.assertEqual(sum(error["type"] == "TimeoutError" for error in errors), 3)
            processes = json.loads((output / "processes.json").read_text(encoding="utf-8"))
            self.assertTrue(all(record["reaped"] for record in processes))
            self.assertTrue(all(type(value) in (str, int, bool) for value in identity().values()))

    def readiness_worker(self, output, mode):
        worker = output / "readiness-worker.py"
        worker.write_text('''import json, os, pathlib, sys, time
from http.server import BaseHTTPRequestHandler, HTTPServer
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")
server = HTTPServer(("127.0.0.1", 0), Handler)
ready, mode = pathlib.Path(sys.argv[1]), sys.argv[2]
with ready.open("x", encoding="utf-8") as stream:
    stream.write("{")
    stream.flush()
    os.fsync(stream.fileno())
    time.sleep(0.15)
    if mode == "never-complete":
        time.sleep(30)
    receipt = {"host": "127.0.0.1", "port": server.server_port,
               "pid": os.getpid() + (1 if mode == "wrong-pid" else 0)}
    stream.write(json.dumps(receipt)[1:])
server.serve_forever(poll_interval=0.05)
''', encoding="utf-8")
        return [str(_spawn_interpreter()), "-I", str(worker), str(output / "service.ready.json"), mode]

    def test_partial_ready_publication_waits_for_complete_identity(self):
        with self.retained_directory() as directory:
            output = Path(directory) / "observation"
            output.mkdir()
            owned = []
            try:
                with patch("testlab.distributed.READY_TIMEOUT_SECONDS", 3):
                    run = _start(self.readiness_worker(output, "complete"), output, "service",
                                 output / "service.ready.json", owned)
                self.assertEqual(json.loads((output / "service.ready.json").read_text())["pid"], run["process"].pid)
                self.assertIn("endpoint", run["record"])
            finally:
                for run in reversed(owned):
                    self.assertIsNone(_stop(run, "TEST_CLEANUP"))
            self.assertTrue(all(run["record"]["reaped"] for run in owned))

    def test_never_completed_ready_json_times_out_and_owned_process_is_reaped(self):
        with self.retained_directory() as directory:
            output = Path(directory) / "observation"
            output.mkdir()
            owned = []
            try:
                with patch("testlab.distributed.READY_TIMEOUT_SECONDS", 0.6):
                    with self.assertRaises(TimeoutError):
                        _start(self.readiness_worker(output, "never-complete"), output, "service",
                               output / "service.ready.json", owned)
                self.assertEqual("{", (output / "service.ready.json").read_text())
            finally:
                for run in reversed(owned):
                    self.assertIsNone(_stop(run, "TEST_CLEANUP"))
            self.assertTrue(all(run["record"]["reaped"] for run in owned))

    def test_complete_ready_with_wrong_pid_is_rejected_without_weakening_identity(self):
        with self.retained_directory() as directory:
            output = Path(directory) / "observation"
            output.mkdir()
            owned = []
            try:
                with patch("testlab.distributed.READY_TIMEOUT_SECONDS", 3):
                    with self.assertRaisesRegex(ValueError, "owned loopback process"):
                        _start(self.readiness_worker(output, "wrong-pid"), output, "service",
                               output / "service.ready.json", owned)
            finally:
                for run in reversed(owned):
                    self.assertIsNone(_stop(run, "TEST_CLEANUP"))
            self.assertTrue(all(run["record"]["reaped"] for run in owned))


if __name__ == "__main__":
    unittest.main()
