# Run your first transfer check

[Home](../../README.en.md) · [Read a report](reporting.md) · [Check delivery](reconcile.md) · [Command guide](product.md) · [简体中文](../zh-CN/getting-started.md)

The example starts with a program that can debit the same payment twice. You can watch it fail, see the results after a scripted fix, and inspect the files that passed.

## Install and run

Use Python 3.10 or later. From the repository directory, run the following in an environment where you can install packages. Use an output directory that does not already exist.

```console
python -m pip install .
yanji --lang en --help
yanji --lang en --human demo --output demo-run
```

The demo runs real checks on local SQLite databases. A script replaces the broken program with the bundled fix. It does not call an AI model or use a payment provider.

## Check the outcome

| Stage | What to expect |
| --- | --- |
| Before the fix | The payer loses 250 on a transfer of 125. In another test, a failed credit leaves the payer short by 125. |
| After the fix | The retry and error cases meet the same requirements. The first failure remains on file. |
| Export | The checked copy goes to `demo-run/delivery/artifact`. No production service receives it. |

Open the saved summary and the receipt written during export.

```console
yanji explain --lang en --input demo-run/summary.json
yanji explain --lang en --input demo-run/delivery/receipt.json
```

The receipt identifies the checked files. To see what is currently at the destination, inspect `demo-run/delivery/artifact`. See [Read a report](reporting.md) to trace a finding back to the recorded balances.

To look up a field in the receipt, open the [annotated JSON](records.md). The original values appear under `original`.

```console
yanji records --input demo-run/delivery/receipt.json --lang en
```

## Compare the export with the records

```console
yanji --store demo-run/host reconcile --task demo --delivery demo-run/delivery --human --lang en
```

Supply the directory containing the receipt and the exported files. Without `--delivery`, Yanji only compares the records in the task directory. It won't tell you what's in the export directory now. [See which records it checks](reconcile.md).

## Investigate a different problem

```console
yanji --lang en --human method-demo --output controlled-run
yanji explain --lang en --input controlled-run/summary.json
```

This example uses a different program. The main experiment shows that sending the same request twice causes two credits. The diagnosis passes, but the bug remains. Five additional cases show what happens when the evidence or experiment has a problem.

## If you get stuck

- If a directory already exists, choose a new output name. Use that name in subsequent commands.
- For a text report, add `--human` to `demo` or `reconcile`. `explain` opens a report by default. `records` always shows JSON.
- If you see PENDING, check what is missing. The experiment may already have finished.
- If you only want to read an existing run, open the [recorded examples](../../results/language-review/2026-12-12/README.md). No installation is required.

For your own task, start with the [command guide](product.md). The [experiment guide](examples/index.md) covers additional tools and platform requirements.
