# Check verification and delivery records

[简体中文](../zh-CN/reconcile.md) · [Home](../../README.en.md) · [Get started](getting-started.md) · [Inspect JSON](records.md)

**Did a failed program get exported?** Check what Yanji decided, what the delivery system received, and which files are actually at the destination.

`reconcile` reads saved records and reports differences or gaps. It cannot change a verdict, authorize an export, or stop one. You decide what to do. **Exit code 0 means the command produced a report. A report can still contain serious problems.**

## Run a comparison

After the [transfer demo](getting-started.md), compare the task records and check the export directory.

```console
yanji --store demo-run/host reconcile --task demo --delivery demo-run/delivery --human --lang en
```

- Point `--delivery` at the directory containing `receipt.json` and `artifact/`. For several exports, repeat `--delivery` for each directory. Use the original destination. A copy at a different path cannot tell you what is still at the original location.
- Without `--delivery`, the command checks only the task records. **It doesn't inspect the export directory.** A saved path cannot tell you whether the files are still there.
- Add `--details` for a closer look. Omit `--human` for the full JSON report.
- Each report covers the time of the comparison. Run it again after anything changes.

```console
yanji --store demo-run/host reconcile --task demo --delivery demo-run/delivery --human --lang en --details
yanji --store demo-run/host reconcile --task demo --lang en
```

## Read the findings

| What you see | What you can conclude |
| --- | --- |
| Yanji and the task runner both recorded a failure | The program failed that check. The two records agree on that point. |
| Yanji recorded a failure, but the delivery system received a pass | The records disagree. They do not tell you where the change happened or whether anyone made it deliberately. |
| The delivery system received a pass but reported an export error | A passed check cannot tell you whether delivery succeeded. Inspect the export record and check the destination. |
| Files at the destination differ from the ones checked | The files you read now differ from those Yanji checked. You still need to find out when and why. |
| The original decision is missing | You cannot compare it with the decision the delivery system received. Keep the gap visible. |

One verification attempt can lead to several exports. Compare each export by its own delivery ID. Keep the original failure even when a later fix passes.

Each file can match its own saved digest while the two verdicts disagree. [See which hashes Yanji checks and where it saves them](records.md#how-can-both-hashes-match-when-the-verdicts-disagree).

## Check the files yourself

In the demo, start at `demo-run/host/demo/`. Replace `ATTEMPT` and `DELIVERY` below with the directory names from your run.

| Path | What to check |
| --- | --- |
| `attempts/ATTEMPT/` | The requirements, tools, files, and observations used for this check. Compare `acceptance/acceptance-report.json`, `result.json`, and `receipt.json`. |
| `agent-runs/` | Local requests and responses. The demo uses a script. |
| `deliveries/DELIVERY/request.json` | Which attempt the export used and where the files were meant to go. |
| `deliveries/DELIVERY/source/acceptance-report.json` | Yanji’s original decision when it checked again before export. |
| `deliveries/DELIVERY/received.json` | The decision the delivery system received. |
| `deliveries/DELIVERY/receipt.json` | The files prepared for export. This receipt alone cannot confirm delivery. |
| `deliveries/DELIVERY/outcome.json` | What the delivery system recorded about the export. |

Some exports stop before the recheck. Later files may never exist. Older tasks may lack individual delivery records. For the actual files and receipt, also inspect `demo-run/delivery/artifact/` and `demo-run/delivery/receipt.json`. Open the files directly or use the [JSON view with field notes](records.md).

Separate steps write these local records, but a single account may control them all. They cannot prove the cloud sandbox recorded every action or rule out someone changing all the records together.

## Check the reporting tool

Check the report time and scope first. In JSON, `generated_at` gives the report time. Read `scope` and `progress` to see what the tool checked and how far it got. Look at `findings` and `limits` for problems and unanswered questions. Then pick one check and one delivery and compare the files above yourself.

To reproduce known cases, install this checkout in your Python environment and run the following from the repository root. The tests work in temporary directories.

```console
python -m unittest discover -s tests -p test_delivery_trace.py -v
python -m unittest discover -s tests -p test_attempt_review.py -v
python -m unittest discover -s tests -p test_delivery_review.py -v
```

1. [Delivery recording](../../tests/test_delivery_trace.py) simulates a failure turning into a pass on the way to the delivery system. The test checks that the faulty program actually got out and that both sides kept their own records.
2. [Attempt review](../../tests/test_attempt_review.py) covers missing source reports, dropped requirements, and intact records of failed checks. A program can fail while the records agree.
3. [Delivery review](../../tests/test_delivery_review.py) tests two separate problems. In one, the delivery system receives a pass after a failure and exports the same file Yanji checked. In the other, both records say the check passed, but the file at the destination has changed.

These tests cover specific examples. You can always bypass the report and inspect the originals.
