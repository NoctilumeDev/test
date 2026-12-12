# December 12 results for transfers and delivery records

[Home](../../../README.en.md) · [Read a report](../../../docs/en/reporting.md) · [Report digests](checks.json) · [简体中文](README.zh-CN.md)

**The payer requested a transfer of 125 and lost 250.** In another test the credit failed but the payer still lost 125. The supplied fix passed all six original checks. Both tests used local SQLite databases. No payment provider was involved.

| Report | What the records show | Details |
| --- | --- | --- |
| [Before the fix](en/fail.txt) | Four checks passed and two failed. One request produced two entries. | [Amounts, rules and files](en/fail-details.txt) |
| [After the fix](en/pass.txt) | All six passed. The retry charged once and the failed credit left balances unchanged. | [Individual checks](en/pass-details.txt) |
| [Missing evidence](en/pending.txt) | The experiment finished, but 20 of 87 comparisons were unresolved. The cause remains open. | [Missing readings](en/pending-details.txt) |
| [Successful diagnosis](en/diagnosis.txt) | The comparisons support one explanation. The program still has the defect. | [Competing explanations](en/diagnosis-details.txt) |

## What happened during delivery?

| Experiment | Yanji sent | Delivery received | Files in the export folder |
| --- | --- | --- | --- |
| [Normal delivery](en/normal.txt) | PASS | PASS | Same version as checked |
| [Change the verdict in transit, E04](en/e04.txt) | FAIL | PASS | The version that failed was actually exported |
| [Replace only the exported file, E13](en/e13.txt) | PASS | PASS | Different from the version checked |

In E04, each file matched its digest from the end of delivery, but the verdicts disagreed. In E13, both verdicts agreed. Checking the files revealed the change. [Reconciliation](../../../docs/en/reconcile.md) reports differences. It cannot block or reverse an export. We know the causes because we introduced the faults. A discrepancy alone cannot identify who changed a record.

## Reproduce the runs

Use a Python environment with Yanji installed. From the repository root, run these commands with fresh directory names.

```console
python -I -X utf8 results/language-review/2026-12-12/run_checks.py --workspace checks-run --evidence checks-review
python -I -X utf8 results/language-review/2026-12-12/run_reconciliation.py --workspace delivery-run --evidence delivery-review
```

Each review directory contains a `summary.json` and a `raw-runs.zip`. Times and IDs change on each run. Check local paths before sharing the raw files. The 22 text reports here came from these two runs of the same installation. Paths refer to their respective run directories.

On Windows we ran 55 commands for report checks and 22 for delivery experiments. Reading the reports left the bytes and modification times of 1,256 and 554 files unchanged. All 37 upstream tests passed. Of 246 local tests, 240 passed and six required Linux. These runs used no model provider or cloud sandbox. No independent reader study took place.
