from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from testlab import compiler


ROOT = Path(__file__).resolve().parents[1]
CANDIDATE = ROOT / "experiments/compiler/candidate.py"
IDENTITY_CONTROL = """import argparse, shutil
p=argparse.ArgumentParser(); p.add_argument('--input'); p.add_argument('--output')
a=p.parse_args(); shutil.copyfile(a.input,a.output)
"""


@unittest.skipUnless(compiler.GCC.is_file(), "real GCC is required for native compiler experiments")
class CompilerObserverTests(unittest.TestCase):
    def test_repair_preserves_all_native_results_and_still_transforms_ir(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "fixed"
            result = compiler.observe(ROOT / "experiments/compiler/candidate_fixed.py", output)
            self.assertTrue(result["execution_complete"], (output / "errors.json").read_text())
            self.assertTrue(all(result["fact_validity"].values()))
            self.assertTrue(all(result["facts"][key] for key in compiler.PROPERTIES))
            self.assertEqual(1280, result["facts"]["measurements"]["checked_cases"])
            self.assertEqual(0, result["facts"]["measurements"]["mismatch_count"])
            original = json.loads((output / "source-ir.json").read_text())
            transformed = json.loads((output / "optimized-ir.json").read_text())
            self.assertNotEqual(original, transformed)
            for row, increment in zip(transformed["expressions"], compiler.INCREMENTS):
                self.assertEqual({"op": "lt", "left": {"op": "x"},
                                  "right": {"op": "u8", "value": 256-increment}}, row["expr"])

    def test_detects_real_modular_wraparound_and_retains_native_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "broken"
            result = compiler.observe(CANDIDATE, output)
            self.assertTrue(result["execution_complete"], (output / "errors.json").read_text())
            self.assertTrue(all(result["fact_validity"].values()))
            self.assertTrue(result["facts"]["baseline_matches_oracle"])
            self.assertTrue(result["facts"]["candidate_compiles"])
            self.assertFalse(result["facts"]["semantics_preserved"])
            self.assertFalse(result["facts"]["boundary_cases_preserved"])
            self.assertEqual(1280, result["facts"]["measurements"]["checked_cases"])
            self.assertEqual(513, result["facts"]["measurements"]["mismatch_count"])
            comparisons = json.loads((output / "comparison.json").read_text())
            self.assertIn({"expression": 0, "increment": 1, "x": 255, "expected": 0, "baseline": 0, "actual": 1}, comparisons["mismatches"])
            manifest = json.loads((output / "manifest.json").read_text())
            for artifact in manifest["artifacts"]:
                self.assertEqual(artifact["sha256"], compiler._hash(output / artifact["path"]))
            self.assertEqual(5, len(json.loads((output / "runs.json").read_text())))
            bindings = json.loads((output / "execution-bindings.json").read_text())
            self.assertEqual({"baseline-run", "optimized-run"}, {row["label"] for row in bindings})
            for row in bindings:
                self.assertTrue(row["retained_matches_execution"])
                self.assertEqual(row["sha256_before"], row["sha256_after"])
                self.assertEqual(row["sha256_before"], compiler._hash(Path(row["path"])))

    def test_executable_change_during_post_run_readback_invalidates_semantics(self):
        original_hash = compiler._hash
        hashes = 0
        def mutate_before_second_hash(path):
            nonlocal hashes
            if path.name in ("optimized.exe", "optimized.bin"):
                hashes += 1
                if hashes == 2:
                    path.write_bytes(path.read_bytes() + b"changed after native process exit")
            return original_hash(path)
        with tempfile.TemporaryDirectory() as directory, patch.object(compiler, "_hash", side_effect=mutate_before_second_hash):
            output = Path(directory) / "changed"
            result = compiler.observe(ROOT / "experiments/compiler/candidate_fixed.py", output)
            self.assertFalse(result["execution_complete"])
            self.assertFalse(result["fact_validity"]["semantics_preserved"])
            self.assertFalse(result["fact_validity"]["boundary_cases_preserved"])
            run = json.loads((output / "optimized-run.process.json").read_text())
            self.assertNotEqual(run["executable"]["sha256_before"], run["executable"]["sha256_after"])

    def test_executable_change_after_run_return_is_caught_before_retention(self):
        original_run = compiler._run
        def mutate_after_run(command, output, label, timeout):
            record = original_run(command, output, label, timeout)
            if label == "optimized-run":
                binary = Path(command[0])
                binary.write_bytes(binary.read_bytes() + b"changed after process receipt")
            return record
        with tempfile.TemporaryDirectory() as directory, patch.object(compiler, "_run", side_effect=mutate_after_run):
            output = Path(directory) / "changed"
            result = compiler.observe(ROOT / "experiments/compiler/candidate_fixed.py", output)
            self.assertFalse(result["execution_complete"])
            self.assertFalse(result["fact_validity"]["semantics_preserved"])
            self.assertFalse(result["fact_validity"]["boundary_cases_preserved"])
            bindings = json.loads((output / "execution-bindings.json").read_text())
            optimized = next(row for row in bindings if row["label"] == "optimized-run")
            self.assertEqual(optimized["sha256_before"], optimized["sha256_after"])
            self.assertNotEqual(optimized["sha256_after"], optimized["sha256_retained"])
            self.assertFalse(optimized["retained_matches_execution"])

    def test_identity_transformation_is_a_positive_control_not_a_repair(self):
        with tempfile.TemporaryDirectory() as directory:
            control = Path(directory) / "identity_control.py"
            control.write_text(IDENTITY_CONTROL, encoding="utf-8")
            output = Path(directory) / "control"
            result = compiler.observe(control, output)
            self.assertTrue(result["execution_complete"], (output / "errors.json").read_text())
            self.assertTrue(all(result["facts"][key] for key in compiler.PROPERTIES))

    def test_baseline_oracle_disagreement_cannot_judge_candidate(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(compiler, "_oracle", return_value=1):
            result = compiler.observe(CANDIDATE, Path(directory) / "baseline-mismatch")
            self.assertFalse(result["execution_complete"])
            self.assertTrue(result["fact_validity"]["baseline_matches_oracle"])
            self.assertFalse(result["facts"]["baseline_matches_oracle"])
            self.assertFalse(any(result["fact_validity"][key] for key in compiler.PROPERTIES[1:]))

    def test_completed_candidate_syntax_error_is_a_valid_build_rejection(self):
        with tempfile.TemporaryDirectory() as directory:
            candidate = Path(directory) / "syntax_error.py"
            candidate.write_text("this is not valid python !!!\n", encoding="utf-8")
            result = compiler.observe(candidate, Path(directory) / "rejected")
            self.assertTrue(result["facts"]["baseline_matches_oracle"])
            self.assertTrue(result["fact_validity"]["candidate_compiles"])
            self.assertFalse(result["facts"]["candidate_compiles"])
            self.assertFalse(result["fact_validity"]["semantics_preserved"])

    def test_timeout_is_unknown_and_direct_process_is_reaped(self):
        with tempfile.TemporaryDirectory() as directory:
            candidate = Path(directory) / "timeout.py"
            candidate.write_text("import time\ntime.sleep(60)\n", encoding="utf-8")
            output = Path(directory) / "timeout"
            with patch.object(compiler, "OPTIMIZER_TIMEOUT_SECONDS", 1):
                result = compiler.observe(candidate, output)
            self.assertFalse(result["execution_complete"])
            self.assertFalse(result["fact_validity"]["candidate_compiles"])
            run = json.loads((output / "optimizer.process.json").read_text())
            self.assertTrue(run["timed_out"])
            self.assertTrue(run["reaped"])

    def test_missing_retained_execution_rows_cannot_establish_semantics(self):
        original = compiler._table
        def missing(path):
            if path.name == "optimized-run.stdout.txt":
                raise FileNotFoundError("retained native output was lost")
            return original(path)
        with tempfile.TemporaryDirectory() as directory, patch.object(compiler, "_table", side_effect=missing):
            result = compiler.observe(CANDIDATE, Path(directory) / "missing")
            self.assertFalse(result["execution_complete"])
            self.assertFalse(result["fact_validity"]["semantics_preserved"])
            self.assertFalse(result["fact_validity"]["boundary_cases_preserved"])


class CompilerMissingToolTests(unittest.TestCase):
    def test_missing_compiler_is_not_pass_or_candidate_failure(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(compiler, "GCC", Path(directory) / "missing-gcc"):
            result = compiler.observe(CANDIDATE, Path(directory) / "missing-tool")
            self.assertFalse(result["execution_complete"])
            self.assertFalse(any(result["fact_validity"].values()))

    def test_truncated_table_is_not_complete_domain(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "partial.txt"
            output.write_text("0,0,1\n", encoding="ascii")
            with self.assertRaisesRegex(ValueError, "complete frozen domain"):
                compiler._table(output)


if __name__ == "__main__":
    unittest.main()
