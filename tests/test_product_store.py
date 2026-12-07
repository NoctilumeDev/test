from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from yanji.artifacts import ArtifactError, checked_path, paths_overlap, snapshot_tree, tree_identity, verify_snapshot
from yanji.delivery import DeliveryError, export
from yanji.store import StoreError, TaskStore, json_sha256, read_json, write_json


ROOT = Path(__file__).resolve().parents[1]
CHILD_PYTHON = str(Path(getattr(sys, "_base_executable", sys.executable)).resolve())


class ProductStoreTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        (self.workspace / "main.py").write_bytes(b"print('candidate')\n")
        (self.workspace / "data").mkdir()
        (self.workspace / "data/payload.bin").write_bytes(bytes(range(256)))
        (self.workspace / "empty").mkdir()
        self.store = TaskStore(self.root / "tasks")
        self.contract = {"id": "bounded-example", "version": 1, "open_questions": []}

    def tearDown(self):
        self.temporary.cleanup()

    def create(self, *, contract=None):
        with self.store.locked("task"):
            return self.store.create("task", self.contract if contract is None else contract, self.workspace)

    def prepared(self):
        self.create()
        with self.store.locked("task"):
            attempt, directory = self.store.new_attempt("task")
        candidate = snapshot_tree(self.workspace, directory / "candidate")
        request = {"contract_sha256": json_sha256(self.contract), "candidate_sha256": candidate["sha256"],
                   "attempt_id": attempt}
        verified = {"delivery_eligible": True, "m_verdict": "PASS", "reasons": [],
                    "candidate": candidate, "request": request}
        return attempt, directory, candidate, verified

    def child(self, script: str, *args: str):
        return subprocess.Popen(
            [CHILD_PYTHON, "-I", "-c", "import sys;sys.path.insert(0,sys.argv[1]);" + script,
             str(ROOT / "src"), *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)

    def stop(self, process):
        if process.poll() is None:
            process.kill()
        process.communicate(timeout=5)

    def windows_short_path(self, path):
        import ctypes
        from ctypes import wintypes
        short_path = ctypes.WinDLL("kernel32", use_last_error=True).GetShortPathNameW
        short_path.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
        short_path.restype = wintypes.DWORD
        buffer = ctypes.create_unicode_buffer(32768)
        length = short_path(str(path), buffer, len(buffer))
        if not length:
            self.fail(f"GetShortPathNameW failed: {ctypes.get_last_error()}")
        self.assertLess(length, len(buffer))
        if os.path.normcase(buffer.value) == os.path.normcase(str(path)):
            self.skipTest("Filesystem did not provide a distinct native 8.3 alias")
        self.assertTrue(os.path.samefile(buffer.value, path))
        return Path(buffer.value)

    @unittest.skipUnless(os.name == "nt", "Windows native path aliases")
    def test_windows_case_variants_return_one_canonical_coordinate(self):
        variant = Path(str(self.workspace).swapcase())
        canonical = self.workspace.resolve()
        self.assertEqual(str(checked_path(variant)), str(canonical))
        self.assertEqual(str(checked_path(variant / "future" / "output", exists=False)),
                         str(canonical / "future" / "output"))
        self.assertTrue(paths_overlap(variant / "future", canonical))

    @unittest.skipUnless(os.name == "nt", "Windows native 8.3 aliases")
    def test_windows_short_alias_cannot_bypass_snapshot_overlap(self):
        source = self.root / "Long Candidate Directory"
        source.mkdir()
        (source / "payload.txt").write_text("candidate", encoding="utf-8")
        alias = self.windows_short_path(source)
        self.assertEqual(str(checked_path(alias)), str(source.resolve()))
        self.assertEqual(str(checked_path(alias / "new" / "output", exists=False)),
                         str(source.resolve() / "new" / "output"))
        self.assertTrue(paths_overlap(alias / "nested", source))
        self.assertTrue(paths_overlap(source, alias / "nested"))
        with self.assertRaises(ArtifactError):
            snapshot_tree(source, alias / "nested")
        self.assertFalse((source / "nested").exists())

    @unittest.skipUnless(os.name == "nt", "Windows native 8.3 aliases")
    def test_windows_short_alias_cannot_bypass_task_store_workspace_isolation(self):
        root = self.root / "Long Task Store Directory"
        store = TaskStore(root)
        alias = self.windows_short_path(root)
        aliased_store = TaskStore(alias)
        self.assertEqual(str(store.root), str(aliased_store.root))
        (root / "Nested Candidate Directory").mkdir()
        for workspace in (alias, alias / "Nested Candidate Directory", alias.parent):
            with self.subTest(workspace=workspace):
                with store.locked("blocked"):
                    with self.assertRaises(StoreError):
                        store.create("blocked", self.contract, workspace)
                self.assertFalse(store.task_dir("blocked").exists())

    def test_multifile_snapshot_is_root_independent_and_preserves_empty_directories(self):
        original = tree_identity(self.workspace)
        frozen = snapshot_tree(self.workspace, self.root / "frozen")
        self.assertEqual(frozen["sha256"], original["sha256"])
        self.assertEqual(frozen["files"], original["files"])
        self.assertTrue((Path(frozen["root"]) / "empty").is_dir())
        self.assertTrue(verify_snapshot(frozen))
        (self.workspace / "empty").rmdir()
        self.assertNotEqual(tree_identity(self.workspace)["sha256"], frozen["sha256"])
        (Path(frozen["root"]) / "main.py").write_bytes(b"changed\n")
        with self.assertRaises(ArtifactError):
            verify_snapshot(frozen)

    def test_candidate_rejects_git_overlap_and_hardlinks(self):
        (self.workspace / ".git").write_text("gitdir: elsewhere\n")
        with self.assertRaisesRegex(ArtifactError, "clean delivery tree"):
            tree_identity(self.workspace)
        (self.workspace / ".git").unlink()
        with self.assertRaises(ArtifactError):
            snapshot_tree(self.workspace, self.workspace / "nested")
        try:
            os.link(self.workspace / "main.py", self.workspace / "alias.py")
        except OSError as exc:
            self.skipTest(f"Filesystem cannot create a hardlink: {exc}")
        with self.assertRaises(ArtifactError):
            tree_identity(self.workspace)

    def test_candidate_rejects_symlink_escape(self):
        secret = self.root / "outside.txt"
        secret.write_text("outside")
        try:
            (self.workspace / "escape.txt").symlink_to(secret)
        except OSError as exc:
            self.skipTest(f"OS does not permit this symlink fixture: {exc}")
        with self.assertRaises(ArtifactError):
            tree_identity(self.workspace)

    def test_unauthorized_revision_cannot_replace_contract_or_failed_attempt(self):
        self.create()
        with self.store.locked("task"):
            attempt, directory = self.store.new_attempt("task")
            write_json(directory / "result.json", {"m_verdict": "FAIL", "counterexample": "first"})
            state = self.store.load("task")
            state["status"] = "REJECTED"
            self.store.save("task", state)
            with self.assertRaisesRegex(ValueError, "Direct revision is forbidden"):
                self.store.revise("task", {**self.contract, "version": 2})
            revised = self.store.load("task")
        self.assertEqual(revised["revision"], 1)
        self.assertEqual(revised["attempts"], [attempt])
        self.assertEqual(read_json(directory / "result.json")["m_verdict"], "FAIL")
        self.assertEqual(read_json(self.store.task_dir("task") / "contracts/0001.json"), self.contract)
        with self.assertRaises(FileExistsError):
            write_json(directory / "result.json", {"m_verdict": "PASS"})
        with self.store.locked("task"):
            erased = self.store.load("task")
            erased.update(attempts=[], latest_attempt=None)
            with self.assertRaises(StoreError):
                self.store.save("task", erased)

    def test_open_questions_block_attempt_and_creation_is_exclusive(self):
        state = self.create(contract={**self.contract, "open_questions": ["What input domain?"]})
        self.assertEqual(state["status"], "NEEDS_INPUT")
        with self.store.locked("task"):
            with self.assertRaises(StoreError):
                self.store.new_attempt("task")
            with self.assertRaises(FileExistsError):
                self.store.create("task", self.contract, self.workspace)
        for bad in ("../other", "/absolute", "x/y", "x\\y", "."):
            with self.assertRaises(StoreError):
                self.store.task_dir(bad)

    def test_committed_history_survives_interrupted_state_projection(self):
        self.create()
        original_write = write_json

        def interrupted(path, value, **kwargs):
            if Path(path).name == "state.json":
                raise OSError("simulated interruption after history commit")
            return original_write(path, value, **kwargs)

        with self.store.locked("task"):
            state = self.store.load("task")
            state["status"] = "INTERRUPTED"
            with patch("yanji.store.write_json", side_effect=interrupted):
                with self.assertRaises(OSError):
                    self.store.save("task", state)
            self.assertEqual(self.store.load("task")["status"], "INTERRUPTED")
            self.store.save("task", self.store.load("task"))
        self.assertEqual(read_json(self.store.task_dir("task") / "state.json")["status"], "INTERRUPTED")

    def test_mutating_state_or_old_contract_is_detected(self):
        self.create()
        path = self.store.task_dir("task") / "state.json"
        changed = read_json(path)
        changed["status"] = "DELIVERED"
        write_json(path, changed, replace=True)
        with self.assertRaises(StoreError):
            self.store.load("task")

    def test_process_lock_is_bounded_and_released_after_holder_crash(self):
        self.create()
        ready = self.root / "lock-ready"
        script = ("from pathlib import Path;from yanji.store import TaskStore;import time\n"
                  "s=TaskStore(Path(sys.argv[2]))\n"
                  "with s.locked('task'):\n"
                  " Path(sys.argv[3]).write_text('locked')\n"
                  " time.sleep(30)\n")
        process = self.child(script, str(self.store.root), str(ready))
        try:
            deadline = time.monotonic() + 5
            while not ready.exists() and process.poll() is None and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertTrue(ready.exists())
            with self.assertRaises(TimeoutError):
                with self.store.locked("task", timeout=0.15):
                    self.fail("Cross-process lock was bypassed")
        finally:
            self.stop(process)
        with self.store.locked("task", timeout=1):
            with TaskStore(self.store.root).locked("task", timeout=0.1):
                self.assertEqual(self.store.load("task")["status"], "READY")

    def test_two_process_updates_do_not_lose_history(self):
        self.create()
        script = ("from pathlib import Path;from yanji.store import TaskStore\n"
                  "s=TaskStore(Path(sys.argv[2]))\n"
                  "for i in range(3):\n"
                  " with s.locked('task'):\n"
                  "  state=s.load('task');state['updates']=state.get('updates',0)+1;s.save('task',state)\n")
        children = [self.child(script, str(self.store.root)) for _ in range(2)]
        try:
            for process in children:
                _, stderr = process.communicate(timeout=15)
                self.assertEqual(process.returncode, 0, stderr.decode(errors="replace"))
        finally:
            for process in children:
                self.stop(process)
        self.assertEqual(self.store.load("task")["updates"], 6)

    def test_delivery_exports_verified_bytes_and_reentrant_verifier(self):
        _, _, candidate, verified = self.prepared()

        def verifier(task_id):
            with self.store.locked(task_id, timeout=0.1):
                self.store.load(task_id)
            return verified

        destination = self.root / "delivered"
        result = export(self.store, "task", destination, verifier)
        self.assertEqual(tree_identity(destination / "artifact")["sha256"], candidate["sha256"])
        self.assertEqual(self.store.load("task")["status"], "DELIVERED")
        self.assertEqual(result["receipt_sha256"], hashlib.sha256((destination / "receipt.json").read_bytes()).hexdigest())
        self.assertEqual(read_json(destination / "receipt.json")["request"], verified["request"])
        with self.assertRaises(FileExistsError):
            export(self.store, "task", destination, verifier)

    def test_delivery_rejects_report_pass_without_independent_permission(self):
        _, directory, _, verified = self.prepared()
        write_json(directory / "report.json", {"verdict": "PASS", "agent_done": True})
        verified["delivery_eligible"] = False
        with self.assertRaises(DeliveryError):
            export(self.store, "task", self.root / "blocked", lambda _: verified)
        self.assertFalse((self.root / "blocked").exists())
        self.assertNotEqual(self.store.load("task")["status"], "DELIVERED")

    def test_publication_exports_verified_snapshot_despite_last_moment_workspace_edit(self):
        self.assert_publication_keeps_snapshot(self.root / "published")

    @unittest.skipUnless(os.name == "nt", "Windows native 8.3 aliases")
    def test_publication_edit_is_injected_for_native_short_destination_alias(self):
        self.assert_publication_keeps_snapshot(self.windows_short_path(self.root) / "published")

    def assert_publication_keeps_snapshot(self, destination):
        _, _, candidate, verified = self.prepared()
        canonical_destination = checked_path(destination, exists=False)
        original_rename = os.rename
        edited = []

        def edit_before_real_publication(source, target):
            if checked_path(Path(target), exists=False) == canonical_destination:
                self.assertTrue(Path(source).name.startswith(".yanji-export-incomplete-"))
                (self.workspace / "main.py").write_bytes(b"print('new unverified edit')\n")
                edited.append(True)
            return original_rename(source, target)

        with patch("yanji.delivery.os.rename", side_effect=edit_before_real_publication):
            result = export(self.store, "task", destination, lambda _: verified)

        self.assertEqual(edited, [True])
        self.assertTrue(verify_snapshot(candidate))
        self.assertTrue(verify_snapshot(result["candidate"]))
        self.assertEqual(tree_identity(destination / "artifact")["sha256"], candidate["sha256"])
        self.assertEqual((destination / "artifact/main.py").read_bytes(), b"print('candidate')\n")
        self.assertNotEqual(tree_identity(self.workspace)["sha256"], candidate["sha256"])
        # The receipt binds the exported snapshot. It does not promise that an
        # external editor leaves the workspace unchanged after the last check.
        receipt = read_json(destination / "receipt.json")
        self.assertEqual(receipt["candidate"]["sha256"], candidate["sha256"])
        self.assertEqual(receipt["candidate"]["files"], candidate["files"])
        self.assertEqual(receipt["request"]["candidate_sha256"], candidate["sha256"])

    def test_delivery_rejects_current_tree_and_contract_drift(self):
        _, _, _, verified = self.prepared()
        (self.workspace / "main.py").write_text("changed after acceptance")
        with self.assertRaises(DeliveryError):
            export(self.store, "task", self.root / "changed", lambda _: verified)
        (self.workspace / "main.py").write_bytes(b"print('candidate')\n")
        write_json(self.store.task_dir("task") / "contracts/0001.json",
                   {**self.contract, "version": 2}, replace=True)
        with self.assertRaises((DeliveryError, StoreError)):
            export(self.store, "task", self.root / "stale-contract", lambda _: verified)

    def test_delivery_rejects_old_attempt_and_overlapping_destinations(self):
        _, _, _, verified = self.prepared()
        for target in (self.workspace / "output", self.store.root / "output", self.root):
            with self.assertRaises(DeliveryError):
                export(self.store, "task", target, lambda _: verified)
        with self.store.locked("task"):
            self.store.new_attempt("task")
        with self.assertRaises(DeliveryError):
            export(self.store, "task", self.root / "old-attempt", lambda _: verified)


if __name__ == "__main__":
    unittest.main()
