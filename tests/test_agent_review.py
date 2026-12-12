"""Review the local files without executing the command or opening archived paths."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from veritrail.canonical import sha256_json
from yanji.agent_review import review_agents


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


class AgentReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.task = Path(tmp.name) / "task"
        self.agent = self.task / "agent-runs" / ("agent-" + "a" * 32)
        contract = {"id": "example", "version": 1}
        save(self.task / "contracts/0001.json", contract)
        archive = "C:\\old\\host\\task\\agent-runs\\" + self.agent.name
        # These are archived strings, never paths to open on the current machine.
        self.request = {"task_id": "task", "revision": 1, "workspace": "C:\\old\\work",
                        "contract": contract, "original_contract_sha256": sha256_json(contract),
                        "answers": [], "questions": [], "feedback": {}}
        save(self.agent / "request.json", self.request)
        save(self.agent / "process/stdin.json", self.request)
        reply = {"action": "ask", "questions": ["Keep both versions?"]}
        save(self.agent / "response.json", reply)
        process = {"argv": ["old-executable"], "cwd": self.request["workspace"],
                   "returncode": 0, "cleanup": {"complete": True}, "status": "COMPLETED"}
        for stream in ("stdout", "stderr"):
            data = b"agent says PASS" if stream == "stdout" else b""
            (self.agent / "process" / (stream + ".log")).write_bytes(data)
            process[stream] = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                               "preview": data.decode(), "path": archive + "\\process\\" + stream + ".log"}
        save(self.agent / "process/process.json", process)
        state = {"id": self.task.name, "workspace": self.request["workspace"], "revision": 1,
                 "contract_sha256": sha256_json(contract), "original_contract_sha256": sha256_json(contract),
                 "answers": [], "questions": []}
        self.events = [
            {"kind": "_STATE_COMMITTED", "data": {"state": state}},
            {"kind": "AGENT_RESPONSE", "data": {"directory": archive, "response": {**reply, "process": process}}},
        ]

    def codes(self):
        issues = [issue for row in review_agents(self.task, self.events) for issue in row["issues"]]
        for issue in issues:
            self.assertTrue(issue["file"] and issue["zh"] and issue["en"])
        return {issue["code"] for issue in issues}

    def test_local_records_only_read(self):
        def snapshot():
            return {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.task.rglob("*") if p.is_file()}

        before, history = snapshot(), deepcopy(self.events)
        with patch("subprocess.Popen", side_effect=AssertionError("must not run commands")):
            row, = review_agents(self.task, self.events)
        self.assertEqual(row["issues"], [])
        self.assertEqual((row["agent_id"], row["action"], row["process_status"]), (self.agent.name, "ask", "COMPLETED"))
        self.assertNotIn("PASS", str(row))
        self.assertEqual(before, snapshot())
        self.assertEqual(history, self.events)

    def test_historical_version_and_request(self):
        current = deepcopy(self.events[0])
        current["data"]["state"]["revision"] = 2
        self.events.append(current)
        self.assertEqual(self.codes(), set())
        save(self.agent / "request.json", {**self.request, "revision": 2})
        self.assertEqual(self.codes(), {"AGENT_STDIN_MISMATCH", "AGENT_REQUEST_MISMATCH"})

    def test_contract_and_feedback(self):
        self.request["feedback"] = {"request": {"task_id": "other"}}
        for name in ("request.json", "process/stdin.json"):
            save(self.agent / name, self.request)
        save(self.task / "contracts/0001.json", {"id": "other"})
        self.assertEqual(self.codes(), {"AGENT_CONTRACT_MISMATCH", "AGENT_FEEDBACK_MISMATCH"})

    def test_response_and_command(self):
        save(self.agent / "response.json", {"action": "candidate"})
        self.events[1]["data"]["response"]["process"]["argv"] = ["changed"]
        (self.agent / "process/stdout.log").write_bytes(b"different output")
        self.assertEqual(self.codes(), {"AGENT_REPLY_MISMATCH", "AGENT_PROCESS_MISMATCH", "AGENT_OUTPUT_MISMATCH"})

    def test_missing_files_and_wrong_type(self):
        (self.agent / "process/stderr.log").unlink()
        (self.agent / "response.json").write_bytes(b'{"action":"ask","action":"candidate"}')
        self.assertEqual(self.codes(), {"AGENT_MISSING_FILE", "AGENT_UNREADABLE_FILE"})
        save(self.agent / "response.json", {"action": "done"})
        self.assertIn("AGENT_INVALID_REPLY", self.codes())

    def test_event_coverage_and_unsafe_location(self):
        self.events.append(self.events[1])
        self.assertIn("AGENT_EVENT_COUNT", self.codes())
        self.events.pop()
        self.events[1]["data"]["directory"] = "../task/agent-runs/" + self.agent.name
        self.assertIn("AGENT_INVALID_EVENT", self.codes())
        self.events[1]["data"]["directory"] = "task/agent-runs/agent-" + "b" * 32
        self.assertIn("AGENT_MISSING_DIRECTORY", self.codes())
        self.events.pop()
        self.assertIn("AGENT_EVENT_COUNT", self.codes())

    def test_no_agent(self):
        other = self.task.parent / "other"
        other.mkdir()
        self.assertEqual(review_agents(other, []), [])

    def test_hardlinked_reply(self):
        original = self.agent / "response.json"
        other = self.task.parent / "outside.json"
        try:
            other.hardlink_to(original)
        except OSError as exc:
            self.skipTest(str(exc))
        self.assertIn("AGENT_UNREADABLE_FILE", self.codes())

    def test_linked_process_directory(self):
        outside = self.task.parent / "outside"
        process = self.agent / "process"
        process.rename(outside)
        try:
            process.symlink_to(outside, target_is_directory=True)
        except OSError as exc:
            self.skipTest(str(exc))
        self.assertIn("AGENT_UNREADABLE_FILE", self.codes())
