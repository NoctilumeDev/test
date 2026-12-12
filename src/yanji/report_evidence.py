"""Read an explicitly selected attempt without running a candidate or changing its verdict.

The receipt is a local consistency check. It cannot authenticate a host that can
rewrite both the files and the receipt. Never follow archived absolute paths.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

from veritrail.canonical import sha256_json
from .artifacts import checked_path, tree_identity


class RecordMismatch(ValueError):
    """The saved files cannot safely be described as one observation."""


def _require(condition, field):
    if not condition:
        raise RecordMismatch(field)


@dataclass(frozen=True)
class Transfer:
    scenario: str
    amount: int
    before: tuple[int, int]
    after: tuple[int, int]
    entries: tuple[int, ...]
    business_id: str
    path: str

    @property
    def debit(self):
        return self.before[0] - self.after[0]

    @property
    def credit(self):
        return self.after[1] - self.before[1]


@dataclass(frozen=True)
class Trial:
    name: str
    deliveries: int
    balance: int
    entries: int | None
    path: str


@dataclass(frozen=True)
class Attempt:
    root: Path
    result: dict
    contract: dict
    request: dict
    reported_at: str | None
    transfers: tuple[Transfer, ...]
    trials: tuple[Trial, ...]
    rollback_observed: bool
    overlap_observed: bool

    def check_result(self, value):
        if value is self.result:
            return
        _require(value.get("request") == self.request and all(
            sha256_json(value.get(key)) == sha256_json(self.result[key])
            for key in ("m_verdict", "execution_status", "ledger", "method")), "live / result.json")


class _Reader:
    def __init__(self, directory):
        self.root = checked_path(Path(directory))
        self.receipt = json.loads(checked_path(self.root / "receipt.json").read_bytes())
        self.files = self.receipt["files"]
        _require(isinstance(self.files, dict), "receipt.json")
        actual = tree_identity(self.root)["files"]
        actual.pop("receipt.json", None)
        if self.files != actual:
            different = sorted(k for k in set(self.files) | set(actual) if self.files.get(k) != actual.get(k))
            raise RecordMismatch(", ".join(different[:3]) or "receipt.json")

    def read(self, name, expected=None):
        # Read only known relative filenames. Check the bytes actually parsed,
        # even if a file changed after the directory scan.
        _require(name in self.files, name)
        path = checked_path(self.root / name)
        _require(path.is_relative_to(self.root), name)
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        _require(self.files[name] == digest and (expected is None or digest == expected), name)
        return json.loads(raw)


def _transfers(reader, observation):
    # The aggregate "measurements" is not a valid M fact. Use the observer's
    # original per-scenario snapshots and require the associated validity flags.
    root = "checks/domain/"
    manifest = reader.read(root + "manifest.json")
    hashes = {item["path"]: item["sha256"] for item in manifest["artifacts"]}
    request = reader.read(root + "request.json", hashes["request.json"])
    _require(request["candidate_sha256"] == manifest["candidate_sha256"] ==
             reader.files["candidate/candidate.py"], "candidate/candidate.py")
    _require(type(request["amount"]) is int and request["amount"] > 0, "amount")
    snapshots = reader.read(root + "snapshots.json", hashes["snapshots.json"])
    saved = reader.read(root + "result.json")
    _require(saved["scenario_validity"] == observation["scenario_validity"] and
             sha256_json(saved["facts"]) == sha256_json(observation["facts"]), root + "result.json")
    for case, fact in (("concurrent", "concurrent_idempotent"), ("rollback", "rollback_atomic"),
                       ("normal", "normal_payment_consistent"), ("lost_ack", "lost_ack_retry_idempotent")):
        if (observation["scenario_validity"].get(case) is not True
                or observation["fact_validity"].get(fact) is not True):
            continue
        name = case + "/snapshot.json"
        snap = reader.read(root + name, hashes[name])
        _require(sha256_json(snap) == sha256_json(snapshots[case]), name)
        before, after = snap["before"], snap["after"]
        business_id = snap["business_id"]
        _require(business_id == "payment-" + case and before["ledger"] == [], name)
        _require(before["accounts"] == {"payer": request["initial_balance"], "merchant": 0}, name)
        _require(all(row["business_id"] == business_id for row in after["ledger"]), name)
        amounts = tuple(row["amount"] for row in after["ledger"])
        balances = [(s["accounts"]["payer"], s["accounts"]["merchant"]) for s in (before, after)]
        _require(all(type(n) is int for n in (*balances[0], *balances[1], *amounts)), name)
        yield Transfer(case, request["amount"], *balances, amounts, business_id, root + name)


def _trials(reader, observation, request):
    hashes = {item["path"]: item["sha256"] for item in observation["raw_evidence"]}
    for trial in ("first", "second"):
        for arm in ("baseline", "intervention"):
            name = trial + "_" + arm
            if observation["fact_validity"].get(name) is not True:
                continue
            fact = observation["facts"][name]
            path = "checks/sqlite/" + name + ".json"
            raw = reader.read(path, hashes[name + ".json"])
            _require(sha256_json(raw["facts"]) == sha256_json(fact), path)
            _require(all(fact[key] == request[key] for key in ("attempt_id", "candidate_sha256", "tools_sha256")), path)
            deliveries = fact["input"]["replays"]
            balance = fact["outcome"]["balance"]
            # Do not fill in an omitted reading by counting the raw rows.
            count = fact.get("mechanism", {}).get("same_request_rows")
            _require(type(deliveries) is int and type(balance) is int and
                     (count is None or type(count) is int), path)
            yield Trial(name, deliveries, balance, count, path)


def _link_facts(report, observation, kind):
    """Compare only facts that the original check marked as usable."""
    source = [item for item in report["evidence"] if item["evidence_type"] == "yanji.check." + kind]
    usable = {key: value for key, value in observation["facts"].items()
              if observation["fact_validity"].get(key) is True}
    _require(len(source) == 1 and sha256_json(usable) == source[0]["facts_digest"], "observations.json")
    return usable


def _load_attempt(directory, live):
    """Read the files for this attempt. Mixing attempts must never supply amounts."""
    reader = _Reader(directory)
    receipt = reader.receipt
    contract, request = reader.read("contract.json"), reader.read("request.json")
    result = reader.read("result.json")
    report = reader.read("acceptance/acceptance-report.json")
    _require(receipt["request"] == request and request["attempt_id"] == reader.root.name, "request.json")
    _require(request["contract_sha256"] == sha256_json(contract) == receipt["contract_sha256"], "contract.json")
    selection = reader.read("selection.json")
    _require(request["tools_sha256"] == sha256_json(selection["identity"]) == receipt["tools_sha256"], "selection.json")
    candidate = receipt["candidate"]
    _require(candidate["sha256"] == request["candidate_sha256"] == result["plan"]["subject"]["version"]
             == report["subject"]["version"]
             and candidate["files"] == {k[10:]: v for k, v in reader.files.items() if k.startswith("candidate/")},
             "candidate")
    _require(report["plan"]["sha256"] == result["plan"]["seal"]["digest"], "acceptance plan")
    for spec in result["plan"]["observation_specs"]:
        _require(all(spec["coordinates"][key] == request[key] for key in
                     ("task_id", "attempt_id", "contract_sha256", "candidate_sha256", "tools_sha256")), "coordinates")
    _require(report["verdict"] == result["m_verdict"] == receipt["m_verdict"],
             f"acceptance/acceptance-report.json={report['verdict']}, result.json={result['m_verdict']}, receipt.json={receipt['m_verdict']}")
    _require(report["execution_status"] == result["execution_status"] == receipt["execution_status"], "execution_status")
    rules = {r["id"]: r for r in report["rule_results"]}
    _require(len(rules) == len(report["rule_results"]), "duplicate rule")
    planned = {r["id"] for group in ("assertions", "sufficiency_rules")
               for r in result["plan"][group] if r["id"].startswith("obligation-")}
    _require(planned == {row["rule_result"]["id"] for row in result["ledger"]}
             and len(planned) == len(result["ledger"]), "result.json / ledger")
    for row in result["ledger"]:
        rule = row["rule_result"]
        _require(row["status"] == rule["status"] and sha256_json(rule) == sha256_json(rules[rule["id"]]), rule["id"])
    observations = reader.read("observations.json")
    transfers, trials = (), ()
    facts = {}
    if (contract["checks"] == [{"id": "domain", "adapter": {"kind": "builtin", "domain": "ledger"}}]
            and contract["artifact"]["entrypoint"] == "candidate.py" and "scenario_validity" in observations.get("domain", {})):
        facts = _link_facts(report, observations["domain"], "domain")
        transfers = tuple(_transfers(reader, observations["domain"]))
    if (contract["id"] == "replay-diagnosis" and "raw_evidence" in observations.get("sqlite", {})
            and result["method"].get("experimental_qualification") is True):
        _link_facts(report, observations["sqlite"], "sqlite")
        trials = tuple(_trials(reader, observations["sqlite"], request))
    attempt = Attempt(reader.root, result, contract, request, report.get("created_at"), transfers, trials,
                      facts.get("rollback_fault_observed") is True, facts.get("concurrency_overlapped") is True)
    if live is not None:
        attempt.check_result(live)
    return attempt


def load_attempt(directory, *, live=None):
    """Report damaged or incomplete records without guessing what happened."""
    try:
        return _load_attempt(directory, live)
    except RecordMismatch:
        raise
    except (KeyError, IndexError, TypeError, ValueError, AttributeError, OSError) as exc:
        raise RecordMismatch(f"{type(exc).__name__}: {exc}") from exc
