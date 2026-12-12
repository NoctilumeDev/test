# How to read a Yanji report

[Home](../../README.en.md) · [Get started](getting-started.md) · [Command guide](product.md) · [Check delivery](reconcile.md) · [简体中文](../zh-CN/reporting.md)

Read the first line to see what Yanji checked. A transfer test asks whether the program handled the payment correctly. A diagnosis asks whether the experiment supports an explanation. These questions can have different answers for the same broken program.

## 1. Check the outcome

Here is what the [recorded examples](../../results/language-review/2026-12-12/README.md) mean.

| Example | What happened | What to do with that result |
| --- | --- | --- |
| Transfer checks failed | The payer lost 250 on a transfer of 125. In a separate test, a failed credit left the payer short by 125. | Fix both cases and rerun the same checks before export. |
| Transfer checks passed after the fix | Both cases behaved as required. All six checks passed. | This result applies to the checked version and test conditions. Check the delivery record separately. |
| Diagnosis passed | In a different example, the program credited the same request twice when it arrived twice. | Of the two explanations tested, only duplicate processing fits the records. The bug remains. Decide whether to fix it. |
| Evidence missing | The experiment finished, but the tool did not supply the number of entries for the request. | Find out why the counts were missing. The available evidence cannot confirm the diagnosis. |

The result codes answer one question at a time.

- **FAIL** means usable evidence shows a required condition was violated. Missing data elsewhere cannot erase that failure.
- **PENDING** means there is not enough evidence yet to confirm a pass. Check whether the run finished and which evidence is missing.
- **INCONCLUSIVE** means there is a problem with the records or rules that prevents a reliable decision. Investigate that problem first.
- **PASS** means the requirements for this check were met. It does not establish permission to publish or confirm delivery.

## 2. See why

The local transfer checks start with 1,000 for the payer and 0 for the recipient. The requested amount is 125. Each row below starts with a fresh database.

| Case | Payer after | Recipient after | Ledger entries |
| --- | ---: | ---: | ---: |
| Same transfer ID, before the fix | 750 | 250 | 2 |
| Same transfer ID, after the fix | 875 | 125 | 1 |
| Credit failed, before the fix | 875 | 0 | 0 |
| Credit failed, after the fix | 1,000 | 0 | 0 |

The first version passed four checks and failed two. The six checks include four transfer scenarios and two checks of the test setup. Seeing both processes ready confirms the setup. It cannot tell us that the two debits happened at the exact same instant.

**Why can a diagnosis pass when some predictions fail?** A different example compares two explanations. Each group starts with a balance of zero. One delivery produces a balance of 7. Two deliveries produce 14. The explanation “the program credits a request only once” predicts the wrong balance and entry count in both rounds. Those four mismatches help rule it out.

| Recorded comparison | Matched | Did not match | Could not evaluate |
| --- | ---: | ---: | ---: |
| Diagnosis with both counts and balances | 83 | 4 | 0 |
| Diagnosis with missing counts | 65 | 2 | 20 |

In both rows, only predictions used to compare explanations failed to match. Missing counts in the second row leave 20 checks unresolved. Read the finding and its scope before interpreting the totals.

## 3. Open the records

After running the [demo](getting-started.md), open the summary and the export receipt.

```console
yanji explain --lang en --input demo-run/summary.json --details
yanji explain --lang en --input demo-run/delivery/receipt.json
```

To inspect one attempt, look under `demo-run/host/demo/attempts/`. Replace `ATTEMPT_DIR` below with a full directory path from that run. Choose the folder starting with `attempt-0001-` for the initial failure.

```console
yanji explain --lang en --attempt ATTEMPT_DIR
yanji explain --lang en --attempt ATTEMPT_DIR --details
```

The attempt directory lets Yanji compare the saved result with its supporting records. If you have only a result file and the requirements, use the following command with your own paths.

```console
yanji explain --lang en --input result.json --contract contract.json --details
```

A single file can omit the measurements, version, or time. A failed check alone cannot tell us the amount debited. Supplying a requirements file does not fill in missing observations. Yanji uses it to explain a result only when it matches the recorded requirements.

| File within a saved attempt | What you can check |
| --- | --- |
| `request.json` and `contract.json` | Which task, attempt, program, and requirements were checked. The request time tells you when the check was requested. |
| `result.json` and `acceptance/acceptance-report.json` | The saved result and the acceptance engine's original findings. |
| `observations.json` and `checks/` | What the tools reported. For this example, open `checks/domain/concurrent/snapshot.json` and `checks/domain/rollback/snapshot.json` to see both accounts and the ledger. |
| `candidate/` and `receipt.json` | The checked files and the record of that attempt. The separate export receipt is under `demo-run/delivery/`. |

`verify` runs the checks. `explain` reads saved records. `status` checks whether the results still apply to the current working files. `deliver` checks the saved evidence and files again before exporting. An export receipt records the time it was created. To establish what is at the destination now, inspect the exported files themselves.

## 4. Check the exported files

```console
yanji --store demo-run/host reconcile --task demo --delivery demo-run/delivery --human --lang en
```

This [read-only report](reconcile.md) compares task records and checks the directory you name. If you omit `--delivery`, you only get the comparison of the task records. For example, if Yanji recorded FAIL and the delivery service received PASS, you know the two records disagree. Those records alone cannot tell you who changed the result or whether a file reached its destination.
