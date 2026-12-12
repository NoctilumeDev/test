# Yanji 0.4 user guide

[Home](../../README.en.md) · [Get started](getting-started.md) · [Read a report](reporting.md) · [Check delivery](reconcile.md) · [Experiments and records](examples/index.md) · [简体中文](../zh-CN/product.md)

Use `yanji` to check a program against requirements you agree on in advance. You can change the program yourself or give an agent the feedback and ask for another attempt. Yanji keeps each result and exports a copy of the files that passed.

You decide what matters, who may change the requirements and which actions you allow. Version 0.4 also lets you test competing explanations for a problem. Review the requirements for omissions. Publishing a release still needs separate permission.

## Try a transfer

Use Python 3.10 or later. Run these commands from the repository root. Choose a new output directory for each demo.

```console
python -m pip install .
yanji --lang en --human demo --output demo-run
```

The first version charges twice for one transfer. A script supplies a fix. Yanji runs the SQLite, concurrency and failure checks again, keeps the first failure and exports the checked files to `demo-run/delivery/artifact`. The demo uses a script in place of an AI model. It doesn't measure how much review time you save.

Open the saved summary or export receipt to see what happened.

```console
yanji explain --lang en --input demo-run/summary.json
yanji explain --lang en --input demo-run/delivery/receipt.json
yanji explain --lang en --input demo-run/summary.json --details
yanji --lang en --help
```

`--input` reads the report you name. You can supply a separate `--contract` file to explain the checks if it matches that report. To check the underlying records for one attempt, use `yanji explain --lang en --attempt DIR --details`. Replace `DIR` with that attempt's directory. Neither option reruns the experiment.

Help and reports default to Chinese. Use `--lang en` for English or `--lang zh` for Chinese. `explain` prints a readable report. Other commands return JSON by default. For most commands, add `--human` for a text report and `--details` to expand it. `records` always prints [JSON with field descriptions](records.md).

## Run the checks yourself

This example keeps the program in `example/workspace` and the task records in `host`.

```console
yanji --lang en --human sample --domain ledger --output example
yanji --lang en --human --store host init --task payment --contract example/contract.json --workspace example/workspace
yanji --lang en --human --store host work-order --task payment
yanji --lang en --human --store host verify --task payment
yanji --lang en --human --store host status --task payment
```

The first check finds two problems. One transfer goes through twice. When the credit fails in a separate test, the payer loses money. Expect `verify` to return 2. You can still query the status and use `--attempt` to open any one of the directories under `host/payment/attempts/`.

You can ask an agent to edit the program. To try the supplied fix instead, run the command below. Skip it if you've made your own changes, since it replaces `candidate.py`.

```console
python -c "from shutil import copyfile; copyfile('example/fixed/candidate.py', 'example/workspace/candidate.py')"
```

Run the checks again. If the program passes, export it.

```console
yanji --lang en --human --store host verify --task payment
yanji --lang en --human --store host status --task payment
yanji --lang en --human --store host deliver --task payment --output release
yanji --store host reconcile --task payment --delivery release --human --lang en
```

`deliver` recomputes the decision from the saved observations and compares the workspace to the copy last checked. It exports that copy to a new directory. It won't overwrite an existing directory or rerun experiments. Run `verify` again if you change any files.

Keep the workspace and task records in separate trees. Neither directory may contain the other. Exclude links and `.git` from the workspace. The snapshot includes every file and directory, even empty directories.

<details>
<summary>Automation and exit codes</summary>

A successful `status` query returns 0. Read `delivery_eligible` in the JSON to find out whether the files qualify for export.

When `verify` and `run` return a decision, 0 means the files qualify for export and 2 means they don't. Invalid command arguments can also return 2. Check the error message. A handled input or file error returns 1. An interruption returns 130. The older `testlab` interface uses 0 for eligibility, 1 for ineligibility and 2 for an error.

</details>

## Check what arrived

The [reconciliation report](reconcile.md) compares the saved decisions for a task. Supply `--delivery release` to check the export directory too. For multiple exports, repeat `--delivery` for each directory. Without it the report covers only the task records. An exit code of 0 from `reconcile` means it produced a report. The report may still show discrepancies. A report can flag an inconsistency, but it cannot approve a release, block delivery or rewrite a decision.

## Agree on requirements

Write the requirements in `contract.json`. You can ask an agent to draft them with you.

- What should the program do? Which files and situations does that cover?
- What must always hold? What falls outside this task?
- Which tools will run the checks? What would count as success?
- What questions still need answers?

Yanji checks the file format and references. You still have to check that the requirements cover your goal. Open questions prevent verification. A program also has to do the requested work. A program that does nothing can avoid breaking a rule.

Use `answer --text ...` to save an answer to a question from an agent. For an open question in the saved contract itself, follow the revision process below. Removing a failing check also requires approval.

<details>
<summary>Contract fields and comparisons</summary>

`sample` supplies a complete v1 file.

| Field | What it records |
| --- | --- |
| `schema_version`, `id`, `version` | Format version, contract ID and contract version |
| `goal`, `scope` | The goal and the situations covered |
| `assumptions`, `exclusions`, `controls` | What the checks rely on, what they leave out and the intended test conditions |
| `open_questions` | Questions to resolve before verification |
| `artifact.entrypoint` | Relative path to the program for a built-in checker. Yanji still saves the entire workspace. |
| `checks` | The built-in or external tools to run |
| `obligations` | All required comparisons, fixed before the results are known |

Each obligation has an `id`, `kind`, `statement`, `left`, `operator` and `right`. For example, `{"check":"native","path":"/facts/value"}` selects a reading from the checker named `native`. Compare it with a literal value or a reading from another check.

Include at least one `invariant` for a condition that must hold and one `closure` for a job that must get done. Reference every checker. Yanji rejects duplicate or missing IDs, empty required lists and references to unknown checks. Use integers, booleans, strings, arrays or objects. Scale fractions to integers.

A `precondition` specifies what needs to be true before you can rely on a result. A checker must also mark which individual readings are usable. If a compiler's baseline disagrees with the independent interpreter, a comparison that depends on that baseline cannot establish equivalence. A separate, reliable failure still counts.

If Yanji can't save the checker package during setup, the task stays `BLOCKED`. After fixing the environment you can propose a revision if you registered an approver at setup. An unsuccessful proposal leaves the current requirements in place. A task without an approver cannot change its requirements.

</details>

## Find out why a credit appeared twice

The first command prepares the sample. The second runs the experiment.

```console
yanji --lang en --human method-sample --output controlled-example
yanji --lang en --human method-demo --output controlled-run
```

Each of two trials runs the same Python program twice with separate SQLite databases. Every run starts at zero and uses the same request for 7 CNY. Only the number of times the program receives it changes.

| Deliveries of the same request | Final balance | Credits for that request |
| --- | ---: | ---: |
| One | 7 | 1 |
| Two | 14 | 2 |

Both the balance and the number of credits must match the prediction in both trials. When the other conditions also hold, the evidence supports the conclusion that repeated delivery causes a duplicate credit in this program.

**The diagnosis passed. The program still credits the account twice.**

The demo also changes the currency along with the delivery count, leaves the count unchanged, skips the second trial, omits the credit count or supplies an old attempt ID. Each of these five cases prevents a successful diagnosis. You can inspect the process records and databases.

The experiment compares two explanations chosen in advance. Ruling one out still leaves the other in need of direct evidence. A successful repair alone cannot tell you what caused the original problem.

<details>
<summary>What the experiment and diagnosis records mean</summary>

A v1 report says `metadata-only/1`. It can record a verification result without establishing that anyone ran a controlled experiment. Free text in `controls` describes the plan. A v2 contract adds `experiments`, `diagnoses` and `claims`.

| Experiment field | What Yanji checks |
| --- | --- |
| `binding` | Both runs used the candidate and attempt under review. |
| `fixed`, `environment`, `preconditions` | Readings match the planned values or values from this attempt's request. |
| `intervention` | Only the specified change qualifies, with the required before and after values. |
| `repetitions`, `trials` | The required pairs of runs took place. Two trials cannot reuse the same reading path. |
| `order` | If specified, runs followed that order. An empty setting makes no claim about order. |

A diagnosis names the proposed explanations, their predictions for each pair and the extra direct evidence. Each required claim identifies a prediction that could rule out each listed alternative.

Yanji's decision engine, M, evaluates the requirements. The method report uses those individual results to show `SUPPORTED`, `REFUTED`, `UNKNOWN` or `AMBIGUOUS`. A flawed experiment can fail an overall requirement while leaving the cause unknown. Check which rule failed before concluding that an explanation was refuted. The selected tools still have to measure the right things.

</details>

## Approve a change to the requirements

Register an approver when you create a task. An agent can propose changes, the operator reviews each one and Yanji applies the approved revision.

Removing a requirement, lowering a threshold, narrowing the scope or changing a checker all count as changes, even if the IDs stay the same. Keep the original failure and the reason for each change. Run verification again. Passing the new version says nothing about passing the old one.

Keep the key outside the workspace, checker package, task records and Git repository. Leave it out of agent instructions. Tasks created without `--revision-key` stay closed to revisions, even after an upgrade.

<details>
<summary>Review a proposal and sign each change</summary>

Create a separate task for this example. Replace the private key path with a location you control. Before the third command, copy `example/contract.json` to `revised.json`, keep the same `id`, increase `version` and edit the requirements.

```console
yanji --lang en --human operator-keygen --output /operator-private/revision.key
yanji --lang en --human --store revision-host init --task revised-payment --contract example/contract.json --workspace example/workspace --revision-key /operator-private/revision.key
yanji --lang en --human --store revision-host propose-revision --task revised-payment --contract revised.json --output proposal.json
```

The proposal records both contracts, each change, a frozen copy of the new checker, the task and the expiry. A different checker at the same path appears as `change_authority`. Editing the original checker directory afterward leaves the proposed copy unchanged.

Review `proposal.json`. Save a `decisions.json` array with the exact `change_id` for each change, its `required_action` as the `action` and your reason. This example shows one retirement.

```json
[{"change_id":"copy-the-exact-id","action":"retire","reason":"This requirement falls outside the agreed use. Keep the original failure."}]
```

Cover every change. A blanket approval won't work. Substitute the actual proposal ID in the last command.

```console
yanji --lang en --human authorize-revision --proposal proposal.json --decisions decisions.json --key /operator-private/revision.key --output authorization.json
yanji --lang en --human --store revision-host revise --task revised-payment --proposal-id proposal-ACTUAL-ID --authorization authorization.json --key /operator-private/revision.key
```

Yanji rejects the wrong key, self-reported approval, missing decisions, expired approvals, altered proposals, cross-task use, outdated versions and repeat applications. Unchanged requirements carry forward. The former `revise --contract new.json` shortcut is closed.

In status and work orders, `completion_scope=current_frozen_contract_only` limits the result to the current requirements. The original goal and `authorized_changes` remain visible.

</details>

A signature shows that someone with the registered key signed the decision. The operator and verifier share the key. The signature alone can't identify who signed or tell you whether they understood the change. A program with the same account privileges could steal the key or alter the records. Protect the key and production release permissions separately.

## Use your own checker

The [four built-in experiments](examples/index.md) cover a local transfer, a distributed transfer, a compiler optimization and a Linux memory test. They work with the supplied programs. Renaming a file won't adapt them to an arbitrary system. The memory test needs Linux and GCC. Native Windows can't run it.

For a different system, choose a checker package and keep it separate from the program. Yanji saves a copy and runs that copy. Return the measurements, which ones are usable and where to find the raw records. The interface accepts an empty list of records. An empty list gives the reader nothing to trace.

If a reading is missing, an operation timed out or the environment lacks a tool, say so. A made-up `false` can turn a missing reading into a reported business failure. If the checker actually observes a failure, keep the reading and exit normally so Yanji can evaluate it.

<details>
<summary>External checker interface</summary>

```json
{
  "id": "native",
  "adapter": {
    "kind": "command",
    "pack": "/absolute/operator-owned/probe",
    "argv": ["{python}", "-I", "{pack}/observe.py", "{candidate}", "{output}", "{response}"],
    "timeout_seconds": 60
  }
}
```

Yanji saves the package at setup or revision. Use `{pack}` in `argv` to run the saved script. Add Python's `-B` when importing local modules to avoid writing bytecode into the saved copy. The host runs the command directly, without a shell.

Arguments can use `{python}`, `{pack}`, `{candidate}`, `{output}`, `{request}` and `{response}`. The request arrives as JSON on standard input and as a file. Write the result to `{response}`. In this example, save `actual.txt` in the output directory.

```json
{
  "facts": {"executed": true, "value": 42},
  "fact_validity": {"executed": true, "value": true},
  "execution_complete": true,
  "raw_evidence": ["actual.txt"]
}
```

Mark every reading, including numbers, with a validity flag. A checker can exit successfully and report a value that fails a requirement. Writing `PASS` into the response cannot make Yanji accept the program.

The host saves standard output, errors, the response and raw files. It checks which task, requirements, program and checker they belong to. You still have to trust the checker, its dependencies and the environment. Saving a script doesn't preserve an entire machine or authenticate a fabricated log. Check what the tool measures, how it affects the program and where its conclusions apply. M still needs tools such as GCC, QEMU, a database or an independent reference implementation when the task calls for them.

</details>

## Let an agent make changes and retry

Give an agent the `work-order`, let it edit the workspace and run `verify` yourself. Or configure an agent command and let Yanji run a limited number of attempts.

The loop stops when checks pass, the agent needs an answer, the tool cannot continue, you cancel or the attempt limit runs out. Running out of attempts or saying “done” cannot establish success. Export separately with `deliver`.

<details>
<summary>Agent command interface</summary>

Replace the wrapper path with your own and save this configuration as `agent.json`.

```json
{
  "argv": ["/path/to/agent-wrapper", "{request}", "{response}", "{workspace}"],
  "timeout_seconds": 300
}
```

```console
yanji --lang en --human --store host run --task payment --agent agent.json --max-attempts 3
```

The wrapper reads the request file or standard input, edits only the allowed workspace and writes one response.

- `{"action":"candidate"}` asks Yanji to check the files.
- `{"action":"ask","questions":["Should this also cover refunds?"]}` waits for an answer.
- `{"action":"blocked","reason":"The test database is unavailable."}` explains why work stopped.

`done` is invalid. `--max-attempts` applies to this invocation. The timeout applies to each command, up to one day. There is no cumulative time limit across manual restarts. Configure a wrapper for your chosen provider.

</details>

## Read a decision

Start with the task being checked. M uses the following order.

1. **Cannot judge reliably (`INCONCLUSIVE`).** Records disagree, a rule cannot run or an integrity check failed.
2. **Failed (`FAIL`).** A reliable reading shows a required condition was broken. One payment went through twice, for example.
3. **Need more evidence (`PENDING`).** No decisive failure is established yet. The checks may still be running, a prerequisite may be missing or a completed test may lack an essential reading.
4. **Passed (`PASS`).** The checks established the agreed requirements for this attempt.

A decision alone doesn't tell you that anything shipped. The task may still need an answer or an export. A production release requires its own permission.

Each attempt saves the requirements, files, tools, observations and individual results. Yanji keeps earlier failures, answers, revisions and delivery records. The export receipt lists the files checked. Its `created_at` is when the receipt was created. `request.created_at` is when the check was requested. Neither is a completion time.

Other programs can change files after verification. `status` checks the workspace. Inspect the export directory separately to see what's there now.

<details>
<summary>Files saved for each attempt</summary>

Each run keeps the request, contract, details of the tools and a complete copy of the program. You can also inspect the checker’s original files and observations, the inputs to M, each rule’s result, feedback and the receipt for that run. Yanji can only show what the checkers recorded. [Find the files for each step](reporting.md).

On export, Yanji rebuilds the plan and full list of requirements from the saved contract, recomputes the result, checks the snapshot and writes the artifact and delivery receipt. The report keeps the M decision, diagnosis, task status and export status separate.

The task lock applies only to Yanji operations. If an editor changes the workspace, `status` can show `STALE`. That leaves the history of an earlier export intact.

</details>

## Limits

Yanji controls its own export command. It relies on the host, task store, checkers and approved requirements. A malicious program with the same account privileges can bypass those controls. Timeouts and process cleanup don't isolate hostile code. Protect deployment credentials and the execution environment separately.

File hashes cannot tell you whether a test is correct. A passing example can't establish that the requirements are complete, that all future runs will pass or that an entire compiler or operating system is correct.

The [report guide](reporting.md) covers results, errors and original records. To find out how well readers understand them and how much time they save, follow the [independent reading test](../SEMANTICS_REVIEW_v2.0_REWRITE.en.md).
