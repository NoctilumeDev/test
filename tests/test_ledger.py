from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from testlab import ledger
from testlab.ledger import observe


ROOT = Path(__file__).resolve().parents[1]


class LedgerObserverTests(unittest.TestCase):
    def test_repair_satisfies_the_same_observer_and_preserves_failure_controls(self):
        with tempfile.TemporaryDirectory() as directory:
            result = observe(ROOT / "experiments" / "ledger" / "candidate_fixed.py", Path(directory) / "observation")
            self.assertTrue(result["execution_complete"])
            for key in ("normal_payment_consistent", "concurrent_idempotent", "lost_ack_retry_idempotent",
                        "rollback_atomic", "concurrency_overlapped", "rollback_fault_observed"):
                self.assertTrue(result["facts"][key], key)
            self.assertEqual(result["facts"]["measurements"]["concurrent"]["ledger_count"], 1)
            self.assertEqual(result["facts"]["measurements"]["rollback"]["accounts"], {"payer": 1000, "merchant": 0})

    def test_detects_real_duplicate_and_partial_commit_and_keeps_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "observation"
            result = observe(ROOT / "experiments" / "ledger" / "candidate.py", output)
            self.assertTrue(result["execution_complete"])
            facts = result["facts"]
            self.assertTrue(facts["normal_payment_consistent"])
            self.assertTrue(facts["lost_ack_retry_idempotent"])
            self.assertFalse(facts["concurrent_idempotent"])
            self.assertFalse(facts["rollback_atomic"])
            self.assertEqual(facts["measurements"]["concurrent"]["ledger_count"], 2)
            self.assertEqual(facts["measurements"]["rollback"]["accounts"], {"payer": 875, "merchant": 0})
            runs = json.loads((output / result["observations"]["runs"]).read_text(encoding="utf-8"))
            self.assertEqual(len(runs), 6)
            self.assertTrue(all((output / run["stdout"]).is_file() and (output / run["stderr"]).is_file() for run in runs))
            manifest = json.loads((output / result["observations"]["manifest"]).read_text(encoding="utf-8"))
            self.assertEqual(len([a for a in manifest["artifacts"] if a["path"].endswith(".sqlite3")]), 4)
            with self.assertRaises(FileExistsError):
                observe(ROOT / "experiments" / "ledger" / "candidate.py", output)

    def test_hanging_candidate_is_reaped_and_cannot_count_as_completed(self):
        with tempfile.TemporaryDirectory() as directory:
            candidate = Path(directory) / "hanging.py"
            candidate.write_text("import time\ntime.sleep(30)\n", encoding="utf-8")
            output = Path(directory) / "observation"
            with patch("testlab.ledger.PROCESS_TIMEOUT_SECONDS", 0.1):
                result = observe(candidate, output)
            self.assertFalse(result["execution_complete"])
            self.assertFalse(result["facts"]["normal_payment_consistent"])
            self.assertFalse(result["facts"]["concurrency_overlapped"])
            self.assertFalse(any(result["scenario_validity"].values()))
            runs = json.loads((output / "runs.json").read_text(encoding="utf-8"))
            self.assertEqual(len(runs), 6)
            self.assertTrue(all(run["timed_out"] for run in runs))
            self.assertTrue(all(run["returncode"] is not None for run in runs))

    def test_wait_interruption_reaps_a_real_child_and_retains_abort(self):
        for error_type in (KeyboardInterrupt, RuntimeError):
            with self.subTest(error=error_type.__name__), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                candidate = root / "hanging.py"
                candidate.write_text("import time\ntime.sleep(30)\n", encoding="utf-8")
                output = root / "normal"; output.mkdir()
                run = ledger._launch(candidate, output, "first", output / "unused.sqlite3", "unused")
                process = run["process"]
                original_wait = process.wait
                calls = 0

                def interrupted_wait(*args, **kwargs):
                    nonlocal calls
                    calls += 1
                    if calls == 1:
                        raise error_type("simulated interruption during actual child wait")
                    return original_wait(*args, **kwargs)

                try:
                    with patch.object(process, "wait", side_effect=interrupted_wait):
                        with self.assertRaises(error_type):
                            ledger._finish(run)
                    self.assertIsNotNone(process.poll())
                    receipt = json.loads((output / "first.process.json").read_text(encoding="utf-8"))
                    self.assertTrue(receipt["reaped"])
                    self.assertEqual(receipt["aborted"], error_type.__name__)
                finally:
                    if process.poll() is None:
                        process.kill()
                        original_wait(timeout=5)

    def test_concurrent_wait_interruption_reaps_both_children(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            candidate = root / "barrier_hang.py"
            candidate.write_text(
                "import argparse, pathlib, time\n"
                "p=argparse.ArgumentParser();p.add_argument('--barrier');p.add_argument('--worker')\n"
                "a,_=p.parse_known_args()\n"
                "if a.barrier:\n"
                " b=pathlib.Path(a.barrier);(b/(a.worker+'.ready')).write_text('ready')\n"
                " while not (b/'release').exists():time.sleep(.01)\n"
                " time.sleep(30)\n", encoding="utf-8")
            output = root / "observation"
            owned = []
            original_launch, original_wait = ledger._launch, ledger.subprocess.Popen.wait
            interrupted = False

            def tracked_launch(*args, **kwargs):
                run = original_launch(*args, **kwargs)
                owned.append(run)
                return run

            def interrupted_wait(process, *args, **kwargs):
                nonlocal interrupted
                if "caller-a" in process.args and not interrupted:
                    interrupted = True
                    raise KeyboardInterrupt("first concurrent wait interrupted")
                return original_wait(process, *args, **kwargs)

            try:
                with patch("testlab.ledger._launch", side_effect=tracked_launch), patch.object(
                        ledger.subprocess.Popen, "wait", new=interrupted_wait):
                    with self.assertRaises(KeyboardInterrupt):
                        observe(candidate, output)
                self.assertEqual(len(owned), 3)
                self.assertTrue(all(run["process"].poll() is not None for run in owned))
                abort = json.loads((output / "aborted.json").read_text(encoding="utf-8"))
                self.assertEqual(abort["type"], "KeyboardInterrupt")
                self.assertTrue(all(record["reaped"] for record in abort["processes"]))
            finally:
                for run in owned:
                    if run["process"].poll() is None:
                        run["process"].kill()
                        original_wait(run["process"], timeout=5)

    def test_second_launch_failure_reaps_the_first_concurrent_child(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "observation"
            owned = []
            original_launch = ledger._launch

            def fail_second_launch(*args, **kwargs):
                if args[2] == "caller-b":
                    raise RuntimeError("second launch failed")
                run = original_launch(*args, **kwargs)
                owned.append(run)
                return run

            try:
                with patch("testlab.ledger._launch", side_effect=fail_second_launch):
                    result = observe(ROOT / "experiments" / "ledger" / "candidate_fixed.py", output)
                self.assertFalse(result["execution_complete"])
                self.assertFalse(result["scenario_validity"]["concurrent"])
                self.assertTrue(all(run["process"].poll() is not None for run in owned))
                receipt = json.loads((output / "concurrent" / "caller-a.process.json").read_text(encoding="utf-8"))
                self.assertEqual(receipt["aborted"], "SCENARIO_ABORTED")
                self.assertTrue(receipt["reaped"])
            finally:
                for run in owned:
                    if run["process"].poll() is None:
                        run["process"].kill()
                        run["process"].wait(timeout=5)

    def test_completed_business_error_remains_an_observed_counterexample(self):
        with tempfile.TemporaryDirectory() as directory:
            candidate = Path(directory) / "business_error.py"
            candidate.write_text("raise RuntimeError('business operation rejected')\n", encoding="utf-8")
            result = observe(candidate, Path(directory) / "observation")
            self.assertTrue(result["scenario_validity"]["normal"])
            self.assertFalse(result["facts"]["normal_payment_consistent"])
            self.assertFalse(result["scenario_validity"]["rollback"])


if __name__ == "__main__":
    unittest.main()
