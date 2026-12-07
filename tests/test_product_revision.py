"""Revision authorization is independent of a candidate's desired verdict."""
import copy
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import threading
import unittest
from unittest.mock import patch

from yanji import revision
from yanji.store import StoreError, read_json, write_json
import test_product_workflow as workflow_fixture


class RevisionTests(unittest.TestCase):
    def setUp(self):
        self.fixture = workflow_fixture.WorkflowTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.product, self.contract = self.fixture.product, self.fixture.contract
        self.key = self.fixture.root / "operator-secret.key"
        revision.create_operator_key(self.key)
        # The ID is a revision-policy fixture, not a claim that arithmetic tests
        # establish payment correctness. It exercises explicit commitment retirement.
        self.contract["obligations"].append({**copy.deepcopy(self.contract["obligations"][1]),
                                             "id": "no-double-charge"})
        self.product.create("task", self.contract, self.fixture.workspace, revision_key=self.key)

    def next_contract(self):
        changed = copy.deepcopy(self.contract)
        changed["version"] += 1
        return changed

    def sign(self, proposal, key=None):
        decisions = [{"change_id": c["change_id"], "action": c["required_action"],
                      "reason": "Operator reviewed this exact test change"} for c in proposal["changes"]]
        return revision.authorize(proposal, key or self.key, decisions)

    def apply(self, proposal, authorization=None):
        return self.product.revise("task", proposal["proposal_id"], authorization or self.sign(proposal), self.key)

    def test_direct_revision_and_legacy_task_have_no_unauthenticated_fallback(self):
        with self.assertRaises(revision.RevisionError):
            self.product.revise("task", self.next_contract())
        with self.product.store.locked("task"):
            with self.assertRaises(revision.RevisionError):
                self.product.store.revise("task", self.next_contract())
        self.product.create("legacy", self.contract, self.fixture.workspace)
        with self.assertRaises(revision.RevisionError):
            self.product.propose_revision("legacy", self.next_contract())
        self.assertEqual(self.product.store.load("task")["revision"], 1)

    def test_actual_legacy_state_without_revision_metadata_can_verify_but_not_gain_authority(self):
        metadata = {"revision_authority", "original_contract_sha256", "original_goal",
                    "revision_history", "applied_revision_proposals"}
        commit = self.product.store._commit
        initial = []

        def create_old_shape(task_id, state):
            if task_id == "old-shape" and not initial:
                state = {key: value for key, value in state.items() if key not in metadata}
                initial.append(True)
            return commit(task_id, state)

        # Strip fields at the initial history commit, so every original state
        # record has the 0.3 shape; this is not a new task with null authority.
        with patch.object(self.product.store, "_commit", side_effect=create_old_shape):
            self.product.create("old-shape", self.contract, self.fixture.workspace)
        state = self.product.store.load("old-shape")
        self.assertTrue(metadata.isdisjoint(state))
        with self.product.store.locked("old-shape"):
            state["status"] = "READY"
            self.product.store.save("old-shape", state)
            for field, value in (("revision_authority", {"fingerprint": "self-approved"}),
                                 ("revision_history", []), ("original_goal", "new goal")):
                with self.subTest(field=field):
                    with self.assertRaises(StoreError):
                        self.product.store.save("old-shape", {**state, field: value})
        checked = self.product.verify("old-shape")
        self.assertTrue(checked["delivery_eligible"], checked)
        self.assertTrue(metadata.isdisjoint(self.product.store.load("old-shape")))
        with self.assertRaises(revision.RevisionError):
            self.product.propose_revision("old-shape", self.next_contract())
        with self.assertRaises(revision.RevisionError):
            self.product.revise("old-shape", self.next_contract())

    def test_delete_observer_scope_and_threshold_changes_require_each_explicit_action(self):
        changed = self.next_contract()
        changed["obligations"] = [o for o in changed["obligations"] if o["id"] != "no-double-charge"]
        changed["obligations"][1]["right"] = -2
        changed["scope"] = "A narrower domain than originally selected"
        changed["checks"][0]["adapter"]["timeout_seconds"] = 10
        proposal = self.product.propose_revision("task", changed)
        actions = {c["path"]: c["required_action"] for c in proposal["changes"]}
        self.assertEqual(actions["/obligations/no-double-charge"], "retire")
        self.assertEqual(actions["/obligations/sum"], "replace")
        self.assertEqual(actions["/scope"], "change_scope")
        self.assertEqual(actions["/checks/native"], "change_authority")
        decisions = [{"change_id": c["change_id"], "action": c["required_action"],
                      "reason": "Operator reviewed this exact test change"} for c in proposal["changes"]]
        for malformed in ([], decisions[:-1], decisions + decisions[:1],
                          [{**decisions[0], "action": "approved"}, *decisions[1:]],
                          [{**decisions[0], "reason": " "}, *decisions[1:]]):
            with self.subTest(decisions=malformed):
                with self.assertRaises(revision.RevisionError):
                    revision.authorize(proposal, self.key, malformed)
        with self.assertRaises(revision.RevisionError):
            self.apply(proposal, {"approved_by": "operator"})
        self.assertEqual(self.product.store.load("task")["revision"], 1)

    def test_authorized_retirement_preserves_failure_and_requires_new_acceptance(self):
        self.fixture.repair(broken=True)
        failed = self.product.verify("task")
        self.assertEqual(failed["m_verdict"], "FAIL")
        first = self.fixture.attempt()
        changed = self.next_contract()
        changed["obligations"] = [o for o in changed["obligations"] if o["id"] != "no-double-charge"]
        changed["obligations"][1]["right"] = -2
        proposal = self.product.propose_revision("task", changed)
        authorized = self.sign(proposal)
        revised = self.apply(proposal, authorized)
        self.assertFalse(revised["delivery_eligible"])
        self.assertTrue(revised["original_commitments_changed"])
        self.assertEqual(revised["completion_scope"], "current_frozen_contract_only")
        passed = self.product.verify("task")
        self.assertTrue(passed["delivery_eligible"], passed)
        self.assertEqual(read_json(first / "result.json")["m_verdict"], "FAIL")
        old = read_json(self.product.store.task_dir("task") / "contracts/0001.json")
        self.assertIn("no-double-charge", [o["id"] for o in old["obligations"]])
        order = self.product.work_order("task")
        changes = order["authorized_changes"][0]["changes"]
        self.assertTrue(any(c["path"].endswith("no-double-charge") and c["required_action"] == "retire" for c in changes))
        self.assertNotIn(str(self.key), str(order))
        self.assertNotIn(self.key.read_bytes().hex(), str(order))
        with self.assertRaisesRegex(revision.RevisionError, "consumed"):
            self.apply(proposal, authorized)

    def test_old_pass_is_not_reused_for_an_authorized_scope_revision(self):
        self.assertTrue(self.product.verify("task")["delivery_eligible"])
        changed = self.next_contract()
        changed["scope"] += "; operator-approved clarification"
        proposal = self.product.propose_revision("task", changed)
        revised = self.apply(proposal)
        self.assertFalse(revised["delivery_eligible"])
        self.assertTrue(self.product.verify("task")["delivery_eligible"])

    def test_same_path_changed_observer_is_explicit_and_post_approval_source_edits_are_not_adopted(self):
        observer = self.fixture.pack / "observe.py"
        observer.write_text(observer.read_text(encoding="utf-8") + "\n# selected tool revision\n", encoding="utf-8")
        proposal = self.product.propose_revision("task", self.next_contract())
        self.assertTrue(any(c["path"] == "/authority_selection" for c in proposal["changes"]))
        signed = self.sign(proposal)
        frozen = Path(proposal["selection"]["authorities"]["native"]["pack"]["root"]) / "observe.py"
        selected_bytes = frozen.read_bytes()
        observer.write_text("raise RuntimeError('not approved')\n", encoding="utf-8")
        self.apply(proposal, signed)
        self.assertEqual(frozen.read_bytes(), selected_bytes)
        self.assertTrue(self.product.verify("task")["delivery_eligible"])

    def test_changed_proposal_frozen_tool_wrong_key_expiry_and_cross_task_are_rejected(self):
        proposal = self.product.propose_revision("task", self.next_contract())
        signed = self.sign(proposal)
        altered = copy.deepcopy(proposal)
        altered["contract"]["scope"] = "tampered"
        with self.assertRaises(revision.RevisionError):
            self.sign(altered)
        other_key = self.fixture.root / "wrong.key"
        revision.create_operator_key(other_key)
        with self.assertRaises(revision.RevisionError):
            self.product.revise("task", proposal["proposal_id"], signed, other_key)
        with patch("yanji.revision.time.time", return_value=signed["expires_at"]):
            with self.assertRaises(revision.RevisionError):
                self.apply(proposal, signed)
        altered_authorization = copy.deepcopy(signed)
        altered_authorization["decisions"][0]["reason"] = "Different operator decision"
        with self.assertRaisesRegex(revision.RevisionError, "signature"):
            self.apply(proposal, altered_authorization)
        self.product.create("other", self.contract, self.fixture.workspace, revision_key=self.key)
        other = self.product.propose_revision("other", self.next_contract())
        with self.assertRaises(revision.RevisionError):
            self.product.revise("other", other["proposal_id"], signed, self.key)
        frozen = Path(proposal["selection"]["authorities"]["native"]["pack"]["root"]) / "observe.py"
        frozen.write_bytes(b"print('tampered frozen tool')\n")
        with self.assertRaisesRegex(revision.RevisionError, "package or executable changed"):
            self.apply(proposal, signed)
        self.assertEqual(self.product.store.load("task")["revision"], 1)

    def test_storage_revision_locks_validation_and_commit_against_competing_base_approvals(self):
        proposals = []
        for scope in ("First proposed scope", "Second proposed scope"):
            contract = self.next_contract()
            contract["scope"] = scope
            proposal = self.product.propose_revision("task", contract)
            proposals.append((proposal, self.sign(proposal)))
        barrier = threading.Barrier(2)

        def apply_direct(item):
            proposal, authorization = item
            barrier.wait(timeout=10)
            try:
                # No Product lock: this exercises the public storage boundary.
                self.product.store.revise("task", proposal_id=proposal["proposal_id"],
                                          authorization=authorization, key_path=self.key)
                return "APPLIED"
            except revision.RevisionError:
                return "REJECTED"

        with ThreadPoolExecutor(max_workers=2) as workers:
            results = list(workers.map(apply_direct, proposals))
        self.assertCountEqual(results, ["APPLIED", "REJECTED"])
        state = self.product.store.load("task")
        self.assertEqual(state["revision"], 2)
        self.assertEqual(len(state["revision_history"]), 1)

    def test_failed_proposal_freeze_does_not_activate_a_partial_revision(self):
        self.assertTrue(self.product.verify("task")["delivery_eligible"])
        changed = self.next_contract()
        changed["checks"][0]["adapter"]["pack"] = str(self.fixture.root / "missing-operator")
        with self.assertRaises(ValueError):
            self.product.propose_revision("task", changed)
        state = self.product.status("task")
        self.assertEqual(state["revision"], 1)
        self.assertTrue(state["delivery_eligible"])

    def test_operator_key_cannot_be_pinned_inside_candidate_or_storage(self):
        inside = self.fixture.workspace / "secret.key"
        revision.create_operator_key(inside)
        with self.assertRaises(revision.RevisionError):
            self.product.create("unsafe", self.contract, self.fixture.workspace, revision_key=inside)
        self.assertFalse(self.product.store.task_dir("unsafe").exists())

    def test_json_bool_and_integer_changes_are_not_silently_equal(self):
        before = {"obligations": [{"id": "threshold", "right": 1}], "nested": {"values": [0, 1]}}
        after = {"obligations": [{"id": "threshold", "right": True}], "nested": {"values": [False, True]}}
        selection = {"identity": {"authorities": {}}}
        changes = revision.changes_between(before, after, selection, selection)
        self.assertEqual({c["path"] for c in changes}, {"/obligations/threshold", "/nested"})


if __name__ == "__main__":
    unittest.main()
