"""Whole product counterexamples with real external programs and multi-file trees."""
import json
import shutil
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from veritrail.canonical import sha256_json
from yanji.artifacts import tree_identity
from yanji import revision
from yanji.store import read_json, write_json
from yanji.workflow import Product


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="yanji-product-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        (self.workspace / "main.py").write_text("from arithmetic import add\nprint(add(20,22))\n", encoding="utf-8")
        self.repair()
        self.pack = self.root / "operator"
        self.pack.mkdir()
        (self.pack / "observe.py").write_text(
            "import json,subprocess,sys\nfrom pathlib import Path\n"
            "candidate,output=Path(sys.argv[1]),Path(sys.argv[2])\n"
            "p=subprocess.run([sys.executable,'-B',str(candidate/'main.py')],capture_output=True,text=True,timeout=5)\n"
            "(output/'actual.txt').write_text(p.stdout+p.stderr,encoding='utf-8')\n"
            "ok=p.returncode==0\n"
            "facts={'executed':ok,'value':int(p.stdout.strip()) if ok else -1}\n"
            "(output/'response.json').write_text(json.dumps({'facts':facts,'fact_validity':{'executed':True,'value':ok},'execution_complete':True}),encoding='utf-8')\n",
            encoding="utf-8")
        self.contract = {"schema_version": 1, "id": "addition", "version": 1,
            "goal": "Deliver a multi-file integer addition program", "scope": "One exact input 20 + 22",
            "assumptions": ["Trusted Python and independent selected operator"],
            "exclusions": ["All arithmetic inputs", "Hostile code"], "controls": ["Fix interpreter and input"],
            "open_questions": [], "artifact": {"entrypoint": "main.py"},
            "checks": [{"id": "native", "adapter": {"kind": "command", "pack": str(self.pack),
                "argv": ["{python}", "-I", "{pack}/observe.py", "{candidate}", "{output}"], "timeout_seconds": 15}}],
            "obligations": [
                {"id": "runs", "kind": "closure", "statement": "Program runs successfully", "left": {"check": "native", "path": "/facts/executed"}, "operator": "eq", "right": True},
                {"id": "sum", "kind": "invariant", "statement": "Independent expected sum is 42", "left": {"check": "native", "path": "/facts/value"}, "operator": "eq", "right": 42}]}
        self.product = Product(self.root / "host")
        self.revision_key = self.root / "revision-operator.key"
        revision.create_operator_key(self.revision_key)

    def repair(self, broken=False):
        (self.workspace / "arithmetic.py").write_text("def add(a,b): return a " + ("-" if broken else "+") + " b\n", encoding="utf-8")

    def create(self):
        return self.product.create("task", self.contract, self.workspace, revision_key=self.revision_key)

    def authorized_revision(self, contract):
        proposal = self.product.propose_revision("task", contract)
        decisions = [{"change_id": c["change_id"], "action": c["required_action"],
                      "reason": "Operator explicitly approves this fixture revision"} for c in proposal["changes"]]
        authorization = revision.authorize(proposal, self.revision_key, decisions)
        return self.product.revise("task", proposal["proposal_id"], authorization, self.revision_key)

    def attempt(self):
        state = self.product.store.load("task")
        return self.product.store.task_dir("task") / "attempts" / state["latest_attempt"]

    def test_failure_repair_export_and_changed_helper_invalidates_pass(self):
        self.repair(broken=True)
        self.create()
        bad = self.product.verify("task")
        self.assertEqual(bad["m_verdict"], "FAIL", bad)
        self.assertFalse(bad["delivery_eligible"])
        with self.assertRaises(Exception):
            self.product.deliver("task", self.root / "denied")
        first = self.attempt()
        self.repair()
        good = self.product.verify("task")
        self.assertTrue(good["delivery_eligible"], good)
        self.assertEqual(len(self.product.status("task")["attempts"]), 2)
        self.assertEqual(read_json(first / "result.json")["m_verdict"], "FAIL")
        exported = self.product.deliver("task", self.root / "delivered")
        self.assertTrue((self.root / "delivered" / "artifact" / "arithmetic.py").is_file(), exported)
        self.assertEqual(tree_identity(self.workspace)["sha256"], tree_identity(self.root / "delivered" / "artifact")["sha256"])
        self.repair(broken=True)
        stale = self.product.status("task")
        self.assertEqual(stale["status"], "STALE", stale)
        self.assertIn("CANDIDATE_CHANGED", stale["reasons"])
        with self.assertRaises(Exception):
            self.product.deliver("task", self.root / "stale")

    def test_tampered_report_cannot_deliver(self):
        self.create()
        self.product.verify("task")
        report = self.attempt() / "result.json"
        value = read_json(report)
        value["m_verdict"] = "FAIL"
        write_json(report, value, replace=True)
        result = self.product.status("task")
        self.assertFalse(result["delivery_eligible"])
        self.assertIn("RETAINED_EVIDENCE_CHANGED_OR_MISSING", result["reasons"])

    def test_omitted_observation_with_rehashed_inventory_still_cannot_pass(self):
        self.create()
        self.product.verify("task")
        attempt = self.attempt()
        write_json(attempt / "observations.json", {}, replace=True)
        receipt = read_json(attempt / "receipt.json")
        files = tree_identity(attempt)["files"]
        files.pop("receipt.json")
        receipt["files"] = files
        write_json(attempt / "receipt.json", receipt, replace=True)
        result = self.product.status("task")
        self.assertFalse(result["delivery_eligible"])
        self.assertEqual(result["m_verdict"], "PENDING", result)
        self.assertTrue(any("PROOF_RECORD_CHANGED" in r for r in result["reasons"]), result)

    def test_revision_and_open_question_need_new_acceptance(self):
        self.create()
        self.assertTrue(self.product.verify("task")["delivery_eligible"])
        revised = json.loads(json.dumps(self.contract))
        revised["version"] = 2
        revised["open_questions"] = ["Should negative integers be included?"]
        self.authorized_revision(revised)
        self.assertFalse(self.product.status("task")["delivery_eligible"])
        self.product.answer("task", "Keep this finite input only")
        self.assertEqual(self.product.status("task")["status"], "NEEDS_INPUT")
        with self.assertRaises(ValueError):
            self.product.verify("task")
        revised["version"] = 3
        revised["open_questions"] = []
        self.authorized_revision(revised)
        self.assertTrue(self.product.verify("task")["delivery_eligible"])

    def test_agent_questions_fake_done_and_budget_are_not_success(self):
        self.create()
        worker = self.root / "agent.py"
        def spec(response):
            worker.write_text("import json,sys\nfrom pathlib import Path\nPath(sys.argv[1]).write_text(" + repr(json.dumps(response)) + ",encoding='utf-8')\n", encoding="utf-8")
            return {"argv": ["{python}", "-I", str(worker), "{response}"], "timeout_seconds": 10}
        asked = self.product.run_agent("task", spec({"action": "ask", "questions": ["Use exact input?"]}), 1)
        self.assertEqual(asked["status"], "NEEDS_INPUT", asked)
        self.assertFalse(asked["delivery_eligible"])
        self.product.answer("task", "Yes")
        done = self.product.run_agent("task", spec({"action": "done"}), 1)
        self.assertFalse(done["delivery_eligible"], done)
        self.assertEqual(done["stop_reason"], "BLOCKED")
        self.repair(broken=True)
        exhausted = self.product.run_agent("task", spec({"action": "candidate"}), 1)
        self.assertEqual(exhausted["stop_reason"], "BUDGET_EXHAUSTED", exhausted)
        self.assertFalse(exhausted["delivery_eligible"])

    def test_selected_operator_is_frozen_and_candidate_cannot_choose_it(self):
        self.create()
        (self.pack / "observe.py").write_text("raise RuntimeError('later unselected edit')\n", encoding="utf-8")
        result = self.product.verify("task")
        self.assertTrue(result["delivery_eligible"], result)
        self.contract["checks"][0]["adapter"]["pack"] = str(self.workspace)
        with self.assertRaises(ValueError):
            self.product.create("untrusted", self.contract, self.workspace)

    def test_cancelled_verifier_stops_agent_loop_without_another_attempt(self):
        self.create()
        cancelled = {"facts": {}, "fact_validity": {}, "execution_complete": False,
                     "process": {"status": "ABORTED"}}
        with patch("yanji.workflow.agents.invoke", return_value={"action": "candidate"}) as agent, \
             patch("yanji.workflow.command_adapter.observe", return_value=cancelled) as observer:
            result = self.product.run_agent("task", {"argv": ["unused"], "timeout_seconds": 10}, 3)
        self.assertEqual(result["stop_reason"], "ABORTED", result)
        self.assertEqual(agent.call_count, 1)
        self.assertEqual(observer.call_count, 1)
        self.assertEqual(len(result["attempts"]), 1)
        self.assertFalse(result["delivery_eligible"])


if __name__ == "__main__":
    unittest.main()
