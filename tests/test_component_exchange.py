"""Exercise both sides of the opt-in protocol through real subprocesses."""
import hashlib
from pathlib import Path
import tempfile
import unittest

from veritrail.canonical import sha256_json
from yanji import agents, command_adapter, exchange
from yanji.artifacts import tree_identity
from yanji.contract import validate_contract
from yanji.reconcile import reconcile
from yanji.store import read_json
from yanji.workflow import Product


# Run the same peer as the agent and as the operator's checker. Each invocation
# starts an independent interpreter with just this checkout on its import path.
_PEER = """
import hashlib, json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from yanji import exchange
from veritrail.canonical import sha256_json

mode = sys.argv[2]
request, target, candidate, previous = map(Path, sys.argv[3:])
message = exchange.validate(json.loads(sys.stdin.buffer.read()))
assert exchange.load(request) == message
if mode == 'reuse':
    target.write_bytes(previous.read_bytes())
    sys.exit(0)
if message['event'] == 'assignment':
    data = {'action': 'candidate'}
    if mode == 'ask':
        data = {'action': 'ask', 'questions': ['Keep both files?']}
    if mode == 'candidate':
        (candidate / 'answer.txt').write_bytes(b'42')
    reply = exchange.reply(message, 'agent_reply', data)
else:
    assert message['event'] == 'check_request'
    value = (candidate / 'answer.txt').read_bytes()
    raw = Path('readback.txt')
    raw.write_bytes(value)
    digest = hashlib.sha256(value).hexdigest()
    data = dict(check_id=message['data']['check_id'], facts={'present': True, 'answer': int(value)},
                fact_validity={'present': True, 'answer': True}, execution_complete=True,
                raw_evidence=[raw.name])
    proof = [] if mode == 'no_digest' else [{'path': raw.name, 'sha256': digest}]
    reply = exchange.reply(message, 'observation', data, evidence=proof)
    if mode == 'digest':
        raw.write_bytes(b'99')
    if mode == 'file':
        raw.unlink()
    if mode == 'wrong_check':
        reply['data']['check_id'] = 'other'
    if mode == 'validity':
        del reply['data']['fact_validity']['answer']
    if mode == 'candidate_change':
        (candidate / 'answer.txt').write_bytes(b'100')
if mode == 'missing':
    reply['missing'].append('answer')
if mode == 'input':
    request.write_bytes(b'{}')
if mode == 'stdin':
    (request.parent / 'process/stdin.json').write_bytes(b'{}')
reply['sha256'] = sha256_json({k:v for k,v in reply.items() if k != 'sha256'})
target.write_text(json.dumps(data if mode == 'legacy' else reply), encoding='utf-8')
"""


class ComponentExchangeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        (self.workspace / "answer.txt").write_bytes(b"40")
        self.pack = self.root / "tools"
        self.pack.mkdir()
        self.peer = self.pack / "peer.py"
        self.peer.write_text(_PEER, encoding="utf-8")
        self.contract = {
            "schema_version": 1, "id": "addition", "version": 1,
            "goal": "Write the sum to answer.txt", "scope": "20 + 22",
            "assumptions": [], "exclusions": [], "controls": [], "open_questions": [],
            "artifact": {"entrypoint": "answer.txt"},
            "checks": [{"id": "sum", "adapter": self.spec("read", checker=True)}],
            "obligations": [
                {"id": "written", "kind": "closure", "statement": "The file exists",
                 "left": {"check": "sum", "path": "/facts/present"}, "operator": "eq", "right": True},
                {"id": "value", "kind": "invariant", "statement": "The answer is 42",
                 "left": {"check": "sum", "path": "/facts/answer"}, "operator": "eq", "right": 42}]}
        self.product = Product(self.root / "store")

    def spec(self, mode, checker=False, previous="unused"):
        tool = "{pack}/peer.py" if checker else str(self.peer)
        argv = ["{python}", "-I", "-B", tool, str(Path(exchange.__file__).resolve().parents[1]),
                mode, "{request}", "{response}", "{candidate}" if checker else "{workspace}", str(previous)]
        spec = {"protocol": exchange.PROTOCOL, "timeout_seconds": 10, "argv": argv}
        if checker:
            spec.update(kind="command", pack=str(self.pack))
        return spec

    def test_candidate_to_check_and_read_only_review(self):
        self.product.create("task", self.contract, self.workspace)
        status = self.product.run_agent("task", self.spec("candidate"), 1)
        self.assertEqual(status.get("stop_reason"), "VERIFIED", status)
        task = self.product.store.task_dir("task")
        agent, = (task / "agent-runs").iterdir()
        attempt, = (task / "attempts").iterdir()
        checker = attempt / "checks/sum"
        for folder, event, reply in ((agent, "assignment", "agent_reply"), (checker, "check_request", "observation")):
            request = exchange.load(folder / "request.json", event=event)
            exchange.load(folder / "response.json", event=reply, parent=request)
            self.assertEqual((folder / "request.json").read_bytes(), (folder / "process/stdin.json").read_bytes())
        self.assertEqual(exchange.load(checker / "request.json"), exchange.load(attempt / "messages/request-sum.json"))
        self.assertEqual(read_json(checker / "observation.json")["facts"]["answer"], 42)
        before = tree_identity(task)
        review = reconcile(self.product.root, "task")
        self.assertEqual(review["findings"], [])
        self.assertEqual(review["agent_runs"][0]["action"], "candidate")
        self.assertEqual(before, tree_identity(task))
        # A new valid reply with the same action is still not the one that ran.
        other = exchange.reply(exchange.load(agent / "request.json"), "agent_reply", {"action": "candidate"},
                               recorded_at="2001-01-01T00:00:00Z")
        (agent / "response.json").unlink()
        exchange.save(agent / "response.json", other)
        review = reconcile(self.product.root, "task")
        self.assertIn("AGENT_MESSAGE_REPLY", {item["code"] for item in review["findings"]})

    def test_agent_refuses_replay_legacy_reply_and_changed_input(self):
        self.product.create("task", self.contract, self.workspace)
        order = self.product.work_order("task")
        first = self.root / "first"
        valid = agents.invoke(self.spec("ask"), order, self.workspace, first)
        self.assertEqual(valid["questions"], ["Keep both files?"])
        for mode in ("reuse", "legacy", "missing", "input", "stdin"):
            with self.subTest(mode=mode):
                spec = self.spec(mode, previous=first / "response.json")
                response = agents.invoke(spec, order, self.workspace, self.root / mode)
                self.assertEqual(response["process"]["status"], "COMPLETED", response)
                self.assertEqual(response["action"], "blocked", response)
                self.assertIsNone(response["message"]["response_sha256"])

    def check(self, mode):
        spec = self.spec(mode, checker=True, previous=self.root / "no_digest/sum/response.json")
        frozen = command_adapter.freeze(spec, self.root / ("frozen-" + mode))
        request = dict(task_id="task", attempt_id=mode, candidate_sha256=tree_identity(self.workspace)["sha256"],
                       contract_sha256=sha256_json(self.contract), tools_sha256=sha256_json(frozen),
                       created_at="2026-12-01T12:30:00Z")
        message = exchange.make(
            "check_request", task_id="other" if mode == "wrong_task" else "task", object_id="addition",
            version=request["candidate_sha256"], contract_sha256=request["contract_sha256"], run_id=mode,
            data=dict(check_id="other" if mode == "wrong_path" else "sum",
                      tools_sha256="0" * 64 if mode == "wrong_tool" else request["tools_sha256"],
                      created_at=request["created_at"]))
        if mode == "wrong_files":
            (self.workspace / "answer.txt").write_bytes(b"41")
        if mode == "no_request":
            message = None
        return command_adapter.observe(frozen, self.workspace, request, self.root / mode / "sum", message=message)

    def test_wrong_request_does_not_launch_a_checker(self):
        for mode in ("wrong_tool", "wrong_task", "wrong_path", "no_request", "wrong_files"):
            with self.subTest(mode=mode):
                wrong = self.check(mode)
                self.assertFalse(wrong["execution_complete"])
                self.assertIsNone(wrong["process"])

    def test_checker_binds_request_and_hashes_outputs(self):
        valid = self.check("no_digest")
        self.assertTrue(valid["execution_complete"], valid)
        self.assertEqual(valid["raw_evidence"][0]["sha256"], hashlib.sha256(b"40").hexdigest())
        for mode in ("reuse", "legacy", "input", "wrong_check", "digest", "file", "missing", "validity", "candidate_change"):
            with self.subTest(mode=mode):
                result = self.check(mode)
                self.assertEqual(result["process"]["status"], "COMPLETED", result)
                self.assertFalse(result["execution_complete"], result)
                self.assertEqual(result["facts"], {})
                self.assertIn("error", result)

    def test_unsupported_protocol_is_not_legacy(self):
        self.contract["checks"][0]["adapter"]["protocol"] = "unknown"
        with self.assertRaises(ValueError):
            validate_contract(self.contract)
        with self.assertRaises(ValueError):
            command_adapter.freeze(self.contract["checks"][0]["adapter"], self.root / "unused")
        with self.assertRaises(ValueError):
            agents.invoke({**self.spec("ask"), "protocol": None}, {}, self.workspace, self.root / "unused")
