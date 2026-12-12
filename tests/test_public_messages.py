"""Check data shared by people, agents and the verifier, including mismatched replies."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest

from veritrail.canonical import sha256_json
from yanji import exchange as wire, revision
from yanji.__main__ import main
from yanji.examples import sample
from yanji.reconcile import load_record, reconcile
from yanji.workflow import Product

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples/messages"


def signed(message):
    return {**message, "sha256": sha256_json({k: v for k, v in message.items() if k != "sha256"})}


def run(*args, code=0):
    output = StringIO()
    with redirect_stdout(output):
        actual = main(list(map(str, args)))
    if actual != code:
        raise AssertionError(output.getvalue())
    return output.getvalue()


class ExchangeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.req = wire.load(EXAMPLES / "request.json")
        self.obs = wire.load(EXAMPLES / "observation.json", parent=self.req)

    def test_public_schema_and_examples(self):
        self.assertEqual(load_record(ROOT / "docs/message-v1.schema.json"), wire.schema())
        self.assertEqual({s["properties"]["kind"]["const"] for s in wire.schema()["oneOf"]},
                         {"contract", "authorization", "claim", "observation", "verdict", "action"})
        self.assertIs(self.obs["data"]["facts"]["within_capacity"], False)
        self.assertIsNone(self.obs["data"]["facts"]["payment_count"])
        self.assertEqual(self.obs["data"]["facts"]["tickets_released"], 0)
        for lang in ("zh", "en"):
            args = ["message", "--lang", lang, "--input", EXAMPLES / "observation.json",
                    "--parent", EXAMPLES / "request.json"]
            self.assertEqual(json.loads(run(*args)), self.obs)
            text = run(*args, "--human")
            self.assertIn("payment_records", text)
            self.assertIn("tickets_reserved = 2", text)

    def test_wrong_parent_even_with_recomputed_digests(self):
        for field in ("task_id", "object_id", "version", "contract_sha256", "run_id"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                wire.validate(signed({**self.obs, field: "a"*64}), parent=self.req)
        other = signed({**self.req, "recorded_at": "2026-12-12T00:05:00Z"})
        with self.assertRaises(ValueError):
            wire.validate(self.obs, parent=other)
        with self.assertRaises(ValueError):
            wire.validate(self.obs, event="agent_reply", parent=self.req)
        with self.assertRaises(ValueError):
            wire.reply(self.req, "observation", {**self.obs["data"], "check_id": "wrong"})

    def test_invalid_messages_and_no_authority_from_labels(self):
        with self.assertRaises(ValueError):
            wire.validate({**self.obs, "missing": []})
        for changes in ({"source": "yanji"}, {"kind": "verdict"}, {"verdict": "PASS"},
                        {"recorded_at": "2026-02-30T10:00:00Z"}, {"data": {**self.obs["data"], "execution_complete": 1}},
                        {"data": {**self.obs["data"], "execution_complete": True}},
                        {"data": {**self.obs["data"], "fact_validity": {}}},
                        {"evidence": [{"path": "../elsewhere", "sha256": "0"*64}]}):
            with self.subTest(fields=list(changes)), self.assertRaises(ValueError):
                wire.validate(signed({**self.obs, **changes}))
        target = self.root / "duplicate"
        target.write_text('{"key":1,"key":2}', encoding="utf-8")
        with self.assertRaises(ValueError):
            wire.load(target)
        with self.assertRaises(FileExistsError):
            wire.save(target, self.req)

    def test_recheck_and_reconciliation_read_messages(self):
        sample_dir = sample("ledger", self.root / "example")
        product = Product(self.root / "host")
        contract = load_record(Path(sample_dir["contract"]))
        product.create("local", contract, Path(sample_dir["workspace"]))
        result = product.verify("local")
        attempt = product.root / "local/attempts" / result["request"]["attempt_id"]
        path = attempt / "messages"
        self.assertEqual(wire.load(path / "requirements.json")["data"]["contract"], contract)
        key = contract["checks"][0]["id"]
        question = wire.load(path / f"request-{key}.json")
        message = path / f"findings-{key}.json"
        response = wire.load(message, parent=question)
        self.assertEqual(response["data"]["observation"], load_record(attempt / "observations.json")[key])
        self.assertEqual(wire.load(path / "verdict.json")["data"]["verdict"], result["m_verdict"])
        report = json.loads(run("--store", product.root, "reconcile", "--task", "local", "--message"))
        wire.validate(report, event="reconciliation")
        self.assertEqual(report["data"]["report"]["findings"], [])
        message.write_text(json.dumps(signed({**response, "run_id": "wrong"})), encoding="utf-8")
        self.assertFalse(product.status("local")["delivery_eligible"])
        self.assertIn("ATTEMPT_MESSAGE_MISMATCH", {v["code"] for v in reconcile(product.root, "local")["findings"]})

    def test_signed_approval_still_required(self):
        example = sample("ledger", self.root / "example")
        product = Product(self.root / "host")
        key = self.root / "key"
        revision.create_operator_key(key)
        contract = load_record(Path(example["contract"]))
        product.create("task", contract, Path(example["workspace"]), revision_key=key)
        proposal = product.propose_revision("task", {**contract, "version": contract["version"]+1})
        decisions = [{"change_id": c["change_id"], "action": c["required_action"], "reason": "Reviewed"}
                     for c in proposal["changes"]]
        p, d, a = [self.root / k for k in ("proposal", "decisions", "authorization")]
        p.write_text(json.dumps(proposal), encoding="utf-8")
        d.write_text(json.dumps(decisions), encoding="utf-8")
        run("authorize-revision", "--key", key, "--proposal", p, "--decisions", d, "--output", a, "--message")
        msg = wire.load(a, event="revision_authorization")
        args = ["--store", product.root, "revise", "--task", "task", "--key", key, "--proposal-id",
                proposal["proposal_id"], "--authorization"]
        bad = self.root / "wrong"
        msg["data"]["authorization"]["signature"] = "0"*64
        wire.save(bad, signed(msg))
        run(*args, bad, code=1)
        self.assertEqual(product.status("task")["revision"], 1)
        run(*args, a)
        self.assertEqual(product.status("task")["revision"], 2)
        run(*args, a, code=1)

    def test_draft_confirmation_is_bound_and_cannot_grant_delivery(self):
        example = sample("ledger", self.root / "example")
        contract = load_record(Path(example["contract"]))

        def draft(c):
            return wire.make("draft", task_id="example", object_id=c["id"], run_id="draft-example",
                             contract_sha256=sha256_json(c), version=None,
                             data={"intent": "Check transfers", "contract": c, "context": {}})
        choice = {"decision": "confirm_draft"}
        with self.assertRaises(ValueError):
            wire.reply(draft({**contract, "open_questions": ["Which currency?"]}), "confirmation", choice)
        message = draft(contract)
        accepted = wire.reply(message, "confirmation", choice)
        wire.validate(accepted, parent=message)
        with self.assertRaises(ValueError):
            wire.validate(accepted, parent=draft({**contract, "version": 42}))
        with self.assertRaises(ValueError):
            wire.reply(message, "confirmation", {"decision": "deliver"})
        with self.assertRaises(ValueError):
            wire.validate(accepted, event="revision_authorization")
