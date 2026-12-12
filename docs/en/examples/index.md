# What the examples test

[Home](../../../README.en.md) · [Get started](../getting-started.md) · [Read a report](../reporting.md) · [Earlier runs](history.md) · [简体中文](../../zh-CN/examples/index.md)

Each example starts with a known fault and includes a fix. Try a broken program first. If the checks pass for that version, find out why they missed the fault before relying on the result for the fix.

## Which example should I run?

| Example | What to check | Where it runs |
| --- | --- | --- |
| [Local transfer](../../../src/yanji/data/ledger/contract.json) | Two callers use the same transfer ID. Only one transfer should appear. If crediting the recipient fails, the payer should keep the money. | A local SQLite database for each case. The lost acknowledgment is simulated. |
| [Distributed transfer](../../../src/yanji/data/distributed/contract.json) | The recipient records the credit, but the response gets lost. Restart the payer service and retry. Look for a second credit even if a later correction hides it. | Two HTTP services and a proxy on one machine. Each service has its own database. |
| [Expression optimizer](../../../src/yanji/data/compiler/contract.json) | Add 1 to 255 using an unsigned byte and the result wraps to 0. An optimizer that assumes the result always grows changes the answer. Compare the executable programs against an independent calculation. | GCC on the test host. Five expressions with 256 inputs each. The test does not measure speed. |
| [Private and read-only memory](../../../src/yanji/data/operating_system/contract.json) | A child writes 99 into a private page. The parent should still see 17. A separate write to a read-only page should trigger the Linux signal `SIGSEGV`. | Linux with GCC, including Linux under WSL. Native Windows cannot complete this test. |

The links open the actual contracts. The keys, original text and IDs stay as recorded. Results cover only the files, scenarios and environments checked.

## Run a local check

From the repository root, install the package with `python -m pip install .`. Use a new output directory for each run.

```console
yanji --lang en --human demo --output demo-run
yanji --store demo-run/host reconcile --task demo --delivery demo-run/delivery --human --lang en
```

The [first run guide](../getting-started.md) explains the scripted fix and where to find the export. [Compare the reports and original records](../../../results/language-review/2026-12-12/README.md) without running anything.

## Try the other examples

Run the two-service transfer on its own.

```console
python -I scripts/run_product_domains.py --output runs/services --domains distributed
yanji --store runs/services/distributed/host reconcile --task distributed --delivery runs/services/distributed/delivery --human --lang en
```

On Linux with GCC, you can run all three additional examples together.

```console
python -I scripts/run_product_domains.py --output runs/domains
```

The script expects the known fault to fail, the fix to pass, and the checked files to export. A missing compiler or unsupported platform can leave the check pending and stop the script. A stopped script alone doesn't establish a bug in the program under test.

Open `runs/domains/summary.json` for the combined results. To read a single attempt, replace `ATTEMPT_DIR` with a directory inside, for example, `runs/domains/compiler/host/compiler/attempts/`.

```console
yanji explain --lang en --attempt ATTEMPT_DIR --details
```

## Investigate a fault without fixing it

```console
yanji --lang en --human method-demo --output controlled-run
```

The same request arrives once in one group and twice in the other. Does the program credit it twice? The [report guide](../reporting.md) explains why a diagnosis can pass while the program still has the bug. The [archive](history.md) includes missing evidence, incorrect approvals and a case where a checker missed a duplicate credit.
