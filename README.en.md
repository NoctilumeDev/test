# Yanji

Yanji checks an agent’s work against the requirements you agree on. See what passed, what failed, and what the evidence leaves open.

[简体中文](README.md) · [Get started](docs/en/getting-started.md) · [Read a report](docs/en/reporting.md) · [Check delivery records](docs/en/reconcile.md) · [Inspect JSON](docs/en/records.md) · [Exchange JSON](docs/en/messages.md) · [Command guide](docs/en/product.md)

[**Open the interactive diagram**](https://noctilumedev.github.io/test/#en1) · [Go to the full map](https://noctilumedev.github.io/test/#en9) · [All nine screenshots](#nine-screenshots) · [中文交互版](https://noctilumedev.github.io/test/#zh1)

[![The agent, both reports and the original records reach you separately. You decide what to accept.](docs/architecture/yanji-en.png)](https://noctilumedev.github.io/test/#en9)

[Full-size image](docs/architecture/yanji-en.png) · [Scalable diagram](docs/architecture/yanji-en.svg) · [Offline HTML](docs/architecture/yanji-architecture.html). The 39 checks and the refund policy are examples.

**The payer requested a transfer of 125. The program debited 250.** In another test, the payer lost 125 and the recipient got nothing. Yanji found both problems in a local transfer example. After the fix, the same checks passed. [See the reports and records](results/language-review/2026-12-12/README.md).

You decide what matters and which actions to allow. The agent writes and revises the program. Checkers run the program and record what happened. Yanji uses those records to judge each requirement and keeps the results of every attempt.

## How to check an agent’s work

Start at the AI in the center of the circles. The harness runs tools for the agent. In this design, the harness and sandbox send their own records directly to Yanji. You can hear the agent’s account, read both reports, or check the original records yourself.

You can run checks locally, keep each result, export files, and [compare the delivery records](docs/en/reconcile.md). Reconciliation reports discrepancies. You decide how to respond.

Two fault tests show why the distinction matters. In one, [a program failed its checks but was exported anyway](results/language-review/2026-12-12/en/e04.txt). In the other, [the program passed, but the files at the destination differed from the ones Yanji checked](results/language-review/2026-12-12/en/e13.txt).

Your providers would need to supply protected tool and sandbox records. This release provides English and Chinese reports. It does not include a two-way language compiler.

## Try it

Run these commands from the repository with Python 3.10 or later. Use a new output directory.

```console
python -m pip install .
yanji --lang en --human demo --output demo-run
yanji explain --lang en --input demo-run/summary.json
yanji --store demo-run/host reconcile --task demo --delivery demo-run/delivery --human --lang en
```

The demo runs real SQLite checks. A script copies in the supplied fix, then Yanji checks it again and exports the files to `demo-run/delivery/artifact`. It uses no AI model. The last command compares the exported files with the saved records. Without `--delivery`, it checks only the task records. For individual steps, see [Get started](docs/en/getting-started.md).

Use `--lang en` for English help and reports. Most commands print JSON by default. Add `--human` for a report or `--human --details` to see each check. `explain` displays a saved report by default. It does not repeat the experiment.

To inspect the export receipt, run `yanji records --input demo-run/delivery/receipt.json --lang en`. The [JSON view](docs/en/records.md) explains the fields and includes the original values.

Connecting another agent or checker? Try [a request and reply](docs/en/messages.md). People and programs can use the same JSON to see what was checked, what the tool found and what’s missing.

## What the checks cover

The transfer tests start with 1,000 in the payer's account and 0 in the recipient's account. Each transfer requests 125. The tests check a normal transfer, two processes handling the same transfer ID, a retry after a lost acknowledgment, and a database error while crediting the recipient. The fix groups the duplicate check, balance changes, and ledger entry in one transaction and requires a unique transfer ID.

| Example | What was tested | Where the result applies |
| --- | --- | --- |
| Distributed transfer | Drop the response after the credit commits, restart the payer service, then retry. Also check for a duplicate credit later hidden by compensation. | Two local services with separate databases and real network connections, at the tested failure points. |
| Compiler | Run the original and optimized programs with GCC and compare both with an independent interpreter. | Five unsigned 8-bit expressions over 1,280 input combinations. The tests did not measure speed. |
| Operating system | Check whether a child can change its parent's memory and write to a read-only page. | One child, one page, and the recorded Linux kernel. |

The [experiment guide](docs/en/examples/index.md) covers the broken and fixed programs and the limits of each result. The experiments keep earlier failures, including cases where the checks once accepted a bad result.

To investigate duplicate credits separately, run `yanji --lang en --human method-demo --output controlled-run` in a new directory. It compares one delivery with two and includes five cases where the experiment or its records go wrong. **The experiment confirms that repeated requests cause duplicate credits in this example. The bug is still there.**

## What you can rely on

Yanji 0.4 is a command-line tool. Before exporting files locally, it checks the current files and re-evaluates saved evidence. Your production release system still controls deployment. Keep the task records, check tools, and release credentials protected. A process with the same file permissions could change them. The built-in examples use reviewed programs. Operators choose external commands. Yanji does not sandbox untrusted code.

File hashes can reveal changes. They cannot establish that a check is valid or that the requirements cover every use. The compiler experiment records the GCC driver it uses without separately verifying every internal tool. Yanji itself uses the Python standard library. Some experiments need GCC or Linux.

The [reporting proposal](docs/SEMANTICS_REVIEW_v2.0_REWRITE.en.md) describes the design and its limits. We have not measured how much review time Yanji saves.

<details>
<summary>Project layout, upstream code, and developer commands</summary>

| Path | What's there |
| --- | --- |
| `src/yanji/` | Tasks, saved copies of files, check tools, the optional agent loop, feedback, and export |
| `src/veritrail/` | Frozen upstream acceptance engine (M) and its dependencies |
| `contracts/` | Requirements, scope, and assumptions for the experiments |
| `src/testlab/` | Tools that run programs, introduce faults, observe results, and call M |
| `experiments/` | Broken and fixed programs, plus examples designed to expose gaps in the checks |
| `tests/` | Upstream tests and local checks for experiments and export |

The upstream files come from [VeriTrail `227cc93`](https://github.com/NoctilumeDev/VeriTrail/tree/227cc93f06d0f02eb00f4651c9168592a1141ff6). We extracted the relevant acceptance code without the upstream CLI, browser tools, private R1 workflow, or web interface. See [the file list](UPSTREAM.json), [rules borrowed from R1](R1_REUSE.md), [LICENSE](LICENSE), and [NOTICE](NOTICE).

Use `testlab` to run a single experiment. The first run below should fail with exit code 1. The fixed version should pass with exit code 0.

```powershell
python -m venv .venv
.venv/Scripts/python -m pip install .
.venv/Scripts/python -I -m testlab --lang en --human run --candidate experiments/ledger/candidate.py --contract contracts/ledger-v1.json --output runs/buggy
.venv/Scripts/python -I -m testlab --lang en --human run --candidate experiments/ledger/candidate_fixed.py --contract contracts/ledger-v1.json --output runs/fixed
.venv/Scripts/python -I -m testlab --lang en --human check --candidate experiments/ledger/candidate_fixed.py --contract contracts/ledger-v1.json --output runs/fixed
python scripts/test_all.py
```

For `testlab`, 0 means the local export conditions were met, 1 means they were not, and 2 indicates a command or input error. Nothing is deployed. [Yanji commands](docs/en/product.md) use different exit codes.

On Linux with GCC, use `.venv/bin/python`. Run all three additional experiments with `.venv/bin/python -I scripts/run_domains.py --output runs/cross-domain` or select domains with `--domains distributed compiler`. Choose a new output directory for each run. It holds the program, plan, process records, databases, observations, M report, and receipt. For the memory checks, use Linux or WSL. Native Windows leaves those checks pending. Missing GCC also prevents a pass.

For earlier work, see the [experiment archive](docs/en/examples/history.md), the [0.3 development record](PRODUCT_PLAN.en.md) and the [0.4 plan](docs/METHOD_CONTROLS_PLAN.en.md).

</details>

[Writing guide](docs/LANGUAGE.md) · [Contributor instructions](AGENTS.md)

## Nine screenshots

Select a picture to see it full size, or open the corresponding step in the interactive diagram.

### [1 · AI](https://noctilumedev.github.io/test/#en1)  What can an AI tell you on its own?

[![AI · What can an AI tell you on its own?](docs/architecture/en/01.png)](docs/architecture/en/01.png)

### [2 · Harness](https://noctilumedev.github.io/test/#en2)  Who allowed the tool call?

[![Harness · Who allowed the tool call?](docs/architecture/en/02.png)](docs/architecture/en/02.png)

### [3 · Agent](https://noctilumedev.github.io/test/#en3)  How the AI and harness work together

[![Agent · How the AI and harness work together](docs/architecture/en/03.png)](docs/architecture/en/03.png)

### [4 · Cloud sandbox](https://noctilumedev.github.io/test/#en4)  What actually ran and what changed?

[![Cloud sandbox · What actually ran and what changed?](docs/architecture/en/04.png)](docs/architecture/en/04.png)

### [5 · Evidence and checks](https://noctilumedev.github.io/test/#en5)  Which checks passed and which never ran?

[![Evidence and checks · Which checks passed and which never ran?](docs/architecture/en/05.png)](docs/architecture/en/05.png)

### [6 · Delivery](https://noctilumedev.github.io/test/#en6)  Did you get the version Yanji checked?

[![Delivery · Did you get the version Yanji checked?](docs/architecture/en/06.png)](docs/architecture/en/06.png)

### [7 · Reconciliation](https://noctilumedev.github.io/test/#en7)  What if the two verdicts disagree?

[![Reconciliation · What if the two verdicts disagree?](docs/architecture/en/07.png)](docs/architecture/en/07.png)

### [8 · Two-way language](https://noctilumedev.github.io/test/#en8)  Review the rules and understand the results

[![Two-way language · Review the rules and understand the results](docs/architecture/en/08.png)](docs/architecture/en/08.png)

### [9 · Full map](https://noctilumedev.github.io/test/#en9)  Inspect the evidence, read the reports and hear the agent’s account

[![Full map · Inspect the evidence, read the reports and hear the agent’s account](docs/architecture/en/09.png)](docs/architecture/en/09.png)
