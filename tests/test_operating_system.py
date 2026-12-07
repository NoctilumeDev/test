"""These Linux tests compile C and observe actual fork/memory/signal effects."""
import json
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from testlab import operating_system as os_experiment


ROOT = Path(__file__).resolve().parents[1]
BROKEN = ROOT / "experiments" / "operating_system" / "candidate.c"
FIXED = ROOT / "experiments" / "operating_system" / "candidate_fixed.c"
LINUX_GCC = sys.platform.startswith("linux") and shutil.which("gcc") is not None


class OperatingSystemObserverTests(unittest.TestCase):
    @unittest.skipUnless(LINUX_GCC, "requires actual Linux process-group semantics")
    def test_reaped_leader_does_not_authorize_signalling_an_old_group(self):
        process = subprocess.Popen([sys.executable, "-c", "pass"], start_new_session=True)
        process.wait(timeout=5)
        record = {}
        with patch.object(os_experiment.os, "killpg") as kill_group:
            os_experiment._terminate_group(process, record)
        kill_group.assert_not_called()
        self.assertTrue(record["group_cleanup_skipped_leader_reaped"])

    @unittest.skipUnless(LINUX_GCC, "requires actual Linux process-group semantics")
    def test_interrupted_wait_reaps_the_real_owned_process(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            original_wait = subprocess.Popen.wait
            interrupted = False

            def interrupt_once(process, *args, **kwargs):
                nonlocal interrupted
                if not interrupted:
                    interrupted = True
                    raise KeyboardInterrupt("interrupted real child wait")
                return original_wait(process, *args, **kwargs)

            with patch.object(subprocess.Popen, "wait", new=interrupt_once):
                with self.assertRaises(KeyboardInterrupt):
                    os_experiment._run([sys.executable, "-c", "import time; time.sleep(30)"],
                                       output, "cancel", 10)
            record = json.loads((output / "cancel.process.json").read_text(encoding="utf-8"))
            self.assertEqual(record["aborted"], "KeyboardInterrupt")
            self.assertTrue(record["reaped"])
            self.assertIsNotNone(record["returncode"])

    @unittest.skipUnless(LINUX_GCC, "requires actual Linux and GCC; not a simulated pass")
    def test_repair_preserves_parent_memory_and_kernel_traps_the_write(self):
        with tempfile.TemporaryDirectory() as temporary:
            result = os_experiment.observe(FIXED, Path(temporary) / "fixed")
            self.assertTrue(result["execution_complete"], result)
            self.assertTrue(all(result["fact_validity"].values()))
            self.assertTrue(all(result["facts"][name] for name in os_experiment.DOMAIN_FACTS))
            memory = result["facts"]["measurements"]
            self.assertEqual(memory["fork_private"]["child_value"], 99)
            self.assertEqual(memory["fork_private"]["parent_after"], 17)
            self.assertTrue(memory["readonly"]["child_before_write"])
            self.assertFalse(memory["readonly"]["child_after_write"])
            self.assertEqual(memory["readonly"]["child_signal"], signal.SIGSEGV)
            self.assertEqual(memory["readonly"]["parent_after"], 17)

    def test_unsupported_environment_has_no_valid_domain_proposition(self):
        with tempfile.TemporaryDirectory() as temporary, patch.object(os_experiment.sys, "platform", "win32"):
            output = Path(temporary) / "unavailable"
            result = os_experiment.observe(BROKEN, output)
            self.assertFalse(result["execution_complete"])
            self.assertFalse(any(result["fact_validity"][name] for name in os_experiment.DOMAIN_FACTS))
            self.assertTrue(result["fact_validity"]["linux_environment_available"])
            self.assertFalse(result["facts"]["linux_environment_available"])
            self.assertIn("UNSUPPORTED_PLATFORM_REQUIRES_REAL_LINUX", result["errors"])
            self.assertFalse((output / "memory-probe").exists())

    @unittest.skipUnless(LINUX_GCC, "requires actual Linux and GCC; not a simulated pass")
    def test_real_shared_mapping_and_missing_protection_are_detected(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "broken"
            result = os_experiment.observe(BROKEN, output)
            self.assertTrue(result["execution_complete"], result)
            self.assertTrue(all(result["fact_validity"].values()))
            facts = result["facts"]
            self.assertTrue(facts["writable_page_operates"])
            self.assertFalse(facts["fork_preserves_parent_page"])
            self.assertFalse(facts["readonly_write_traps"])
            self.assertEqual(facts["measurements"]["fork_private"]["parent_after"], 99)
            self.assertEqual(facts["measurements"]["readonly"]["child_signal"], 0)
            self.assertTrue(facts["measurements"]["readonly"]["child_after_write"])
            self.assertTrue(all(record["reaped"] for record in result["observations"].values()))
            bound = json.loads((output / "binary.json").read_text(encoding="utf-8"))
            self.assertEqual(bound["sha256"], os_experiment._hash(output / "memory-probe"))
            self.assertEqual(bound["candidate_sha256"], os_experiment._hash(BROKEN))
            with self.assertRaises(FileExistsError):
                os_experiment.observe(BROKEN, output)

    @unittest.skipUnless(LINUX_GCC, "requires actual Linux and GCC; not a simulated pass")
    def test_real_timeout_is_incomplete_and_not_a_domain_counterexample(self):
        with tempfile.TemporaryDirectory() as temporary:
            candidate = Path(temporary) / "hanging.c"
            candidate.write_text(
                "#include <stddef.h>\n#include <unistd.h>\n"
                "void *candidate_map_private(size_t n) {(void)n; for (;;) pause();}\n"
                "int candidate_make_readonly(void *p,size_t n) {(void)p;(void)n;return 0;}\n",
                encoding="utf-8")
            with patch.object(os_experiment, "PROCESS_TIMEOUT_SECONDS", 0.1):
                result = os_experiment.observe(candidate, Path(temporary) / "timeout")
            self.assertFalse(result["execution_complete"])
            self.assertFalse(any(result["fact_validity"][name] for name in os_experiment.DOMAIN_FACTS))
            runtime = [value for key, value in result["observations"].items() if key != "compile"]
            self.assertEqual(len(runtime), 3)
            self.assertTrue(all(record["timed_out"] and record["reaped"] for record in runtime))


if __name__ == "__main__":
    unittest.main()
