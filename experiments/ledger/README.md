# Local SQLite transfer experiment

`candidate.py` is the intentionally defective first candidate. It is not a
production payment implementation. Preserve its bytes and first observations
before a repair is proposed.

After the retained `runs/01-initial-failure` acceptance result reported
`concurrent-idempotent` and `rollback-atomic` as FAIL, `candidate_fixed.py` was
added. It acquires `BEGIN IMMEDIATE` before the decisive business-ID check,
enforces a unique business ID, and commits both balances and the ledger together.
The barrier remains outside the transaction. A raised credit failure rolls the
whole transaction back. The original candidate and observer are unchanged; the
new candidate requires a fresh run through the same contract.

The observer is `testlab.ledger.observe(candidate: Path, output: Path) -> dict`.
`output` must not exist. Its returned `observations` paths, process stdout/stderr
paths, and manifest paths are relative to that output directory. The process
commands retain the actual absolute execution coordinates.

Candidate protocol:

```text
python -I candidate.py --db DB --business-id ID --amount INTEGER
python -I candidate.py ... --barrier DIR --worker caller-a
```

For the concurrency fixture, write `DIR/WORKER.ready` then wait for `DIR/release`
before mutation. A repaired implementation must cross the barrier before
opening a serializing transaction, and perform the decisive idempotency check
inside that transaction. A successful operation exits zero; an injected SQLite
failure must reach stderr and exit nonzero. No child processes are required or
permitted by this fixture protocol.

The observer initializes a separate database for each scenario, starts actual
Python child processes, and reads the database independently with SQLite's
read-only mode. Its booleans compare balances and ledger rows, never a candidate
`passed` field. Raw process output, exit status, timeout, database files, schema,
readback snapshots, source identity, and artifact hashes are retained.

Four finite cases are exercised: normal transfer, two concurrent callers with
one business ID, a retry after the observer discards the first caller-facing
acknowledgement, and a database trigger aborting the credit statement after the
debit statement. Acknowledgement loss is a local simulation, not a real network
fault. The trigger is installed by the observer, not selected by the candidate.

`execution_complete` measures whether the planned experiment ran; it does not
mean its properties passed. `concurrency_overlapped` and
`rollback_fault_observed` retain scenario-validity witnesses. Processes have a
bounded timeout; cleanup terminates only handles launched by this observer.
`scenario_validity` distinguishes observed properties from scenarios that did
not actually complete. An evidence adapter must omit the corresponding property
when its scenario is invalid; a timeout or missing observation is not a business
counterexample. A completed nonzero business exit can still be a valid observed
failure. Interrupted runs retain process receipts and an `aborted.json` where
possible, after all already-owned direct children have been terminated/reaped.
This runner is not a security sandbox against a malicious program, and the
finite experiment does not establish production payment, all SQLite schedules,
real distributed transactions, crash durability, or an independent trust root.
