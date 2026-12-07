"""Public CLI authorization flow, including denial of legacy bypass syntax."""
import contextlib
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest

from yanji.__main__ import main, parser
from yanji.examples import sample
from yanji.store import read_json, write_json


class MethodCLITests(unittest.TestCase):
    def test_explicit_operator_flow_and_replay_rejection(self):
        with tempfile.TemporaryDirectory(prefix="yanji-cli-method-") as tmp:
            root = Path(tmp)
            store, key = root / "host", root / "operator.key"
            def call(*args):
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    code = main(["--store", str(store), *map(str, args)])
                return code, json.loads(output.getvalue())
            example = sample("ledger", root / "example")
            self.assertEqual(call("operator-keygen", "--output", key)[0], 0)
            self.assertEqual(call("init", "--task", "ledger", "--workspace", example["workspace"],
                                  "--contract", example["contract"], "--revision-key", key)[0], 0)
            new = copy.deepcopy(read_json(Path(example["contract"])))
            new["version"] = 2
            new["scope"] += " Clarified by operator fixture."
            write_json(root / "new.json", new)
            code, proposal = call("propose-revision", "--task", "ledger", "--contract", root / "new.json",
                                  "--output", root / "proposal.json")
            self.assertEqual(code, 0, proposal)
            decisions = [{"change_id": c["change_id"], "action": c["required_action"],
                          "reason": "CLI fixture authorizes this specific clarification"} for c in proposal["changes"]]
            (root / "decisions.json").write_text(json.dumps(decisions), encoding="utf-8")
            code, auth = call("authorize-revision", "--proposal", root / "proposal.json", "--key", key,
                             "--decisions", root / "decisions.json", "--output", root / "auth.json")
            self.assertEqual(code, 0, auth)
            apply = ("revise", "--task", "ledger", "--proposal-id", proposal["proposal_id"],
                     "--authorization", root / "auth.json", "--key", key)
            code, result = call(*apply)
            self.assertEqual(code, 0, result)
            self.assertEqual(result["revision"], 2)
            self.assertFalse(result["delivery_eligible"])
            self.assertEqual(call(*apply)[0], 1)
            self.assertEqual(read_json(root / "proposal.json"), proposal)

    def test_old_direct_revision_cli_is_not_a_fallback(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
            parser().parse_args(["revise", "--task", "x", "--contract", "weaker.json"])
        self.assertEqual(error.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
