# Two-service HTTP retry and restart experiment

`candidate.py` is intentionally broken. It runs one service per process with
`--role sender|receiver --db FILE --ready-file FILE`; the sender additionally
takes `--peer URL`. Every service binds `127.0.0.1` on a dynamically assigned port.
The ready receipt identifies the actual process and bound port. `/health` is a
real HTTP readiness probe; `/pay` and `/credit` carry a business ID and amount.

The observer starts a receiver, its own separate fault-proxy process, and a
sender. Each service owns a separate durable SQLite database. The proxy forwards
real HTTP traffic and, for fault cases, closes the first caller connection only
after reading the receiver's response. The observer additionally reads the
receiver's database before retrying: a response alone is not proof of receipt.
Before any transfer, independent database readback must confirm sender 1000,
receiver 0, and two empty transfer ledgers. The final caller response must be
HTTP 200 as well as the durable effects being correct; a final business error
is a property failure. The first response may be 503 after injected loss.

The three fresh scenarios are normal settlement, lost-response retry, and lost
response followed by a forced sender-process exit and restart against the same
database. The last scenario explicitly retries from the caller. It does not
claim automatic repair with no caller or cross-host/physical-disk durability.

`testlab.distributed.observe(candidate, output)` requires a new output directory.
The result has `facts`, `fact_validity`, `execution_complete`, and paths relative
to output. Invalid scenarios omit the corresponding property from `facts`;
timeouts and missing observations are not fabricated business counterexamples.
Raw HTTP bodies, request/response metadata, proxy events, process logs/receipts,
both databases, snapshots and artifact hashes remain available for readback.
All direct subprocesses are owned and reaped, including on interrupted setup.

The first real M run in `runs/cross-initial/distributed-broken` retained
`COMPLETED / FAIL`: both retry scenarios produced sender 750, receiver 250,
two credits, and an unresolved original PENDING entry. `candidate_fixed.py` was
then added. Each service now atomically decides the durable unique business ID;
sender retry resumes its existing PENDING transfer without a second debit, and
receiver retry returns the already committed credit without a second credit.
That candidate repair preserved the original candidate, observer and contract;
the later observer changes are described below. The contract remains unchanged.

A subsequent cross-review produced `candidate_compensating.py`: it durably
credits twice, then erases the extra row and repairs the balance on confirmation.
The original observer and M both passed this violating candidate because only
the final database state decided the properties. The original direct observer
run is retained in `runs/distributed-observer-counterexample`, and the original
M result in `runs/cross-initial/distributed-compensating-before-review`.
The observer was then corrected, without weakening or changing the contract, to
check every retained `after_first`, restart-before-retry, after-request, and
after-cleanup snapshot for at-most-once effects and matching business ID, amount,
balance and ledger state. This deliberately does not claim that states between
these observed checkpoints have been exhaustively inspected.

The bounded contract is `contracts/distributed-v1.json`; this fixture is not a general proof
of distributed correctness or a sandbox for hostile candidate programs.
