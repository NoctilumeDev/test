# What Yanji 0.3 set out to do and how we checked it

[Home](README.en.md) · [Using Yanji today](docs/en/product.md) · [中文版](PRODUCT_PLAN.md)

This page records the work on version 0.3. For the proposed changes to reports and records, see the [revised reporting draft](docs/SEMANTICS_REVIEW_v2.0_REWRITE.en.md).

The goal for `NoctilumeDev/test` was to ship an installable command-line tool that kept the existing checks and experiments. The version number alone says nothing about how much of the broader approach the tool supports.

## What a user should be able to do

Agree on the requirements with an agent. Save those requirements and the tools that will check them. Each time the agent submits work, keep a complete copy of the files, run the checks, and show what happened for each requirement. After a failure, let the agent fix the program and try again. Before exporting any files, match the requirements, files, tools, and records again and export the exact copy that passed.

This workflow should support both development and investigations. If a task needs a specialist tool and none is available, say which check cannot run. A program can exit normally and still produce the wrong result.

## What version 0.3 had to demonstrate

1. Install the command, sample requirements, and repeatable demos. Run them without importing code from a source checkout.
2. Record the goal, scope, assumptions, exclusions, open questions, required outcomes, and conditions that must always hold. Keep failed items on the list after the results are in.
3. Keep each task's revisions, questions, answers, passes, and failures. Show whether a task has ended separately from whether it passed.
4. Support projects with multiple files, tools chosen by the operator, an optional agent command, and a limit on repair attempts.
5. Send all check results to the same evaluator. A confirmed failure must remain visible when another record is missing. Missing required evidence must prevent a pass.
6. Recheck the files and the decision before export. Old results, edited reports, skipped checks, and substituted files must not inherit an earlier pass.
7. Keep a record of the failure, feedback, repair, retest, and export. Repeat the concurrency, compiler, and Linux memory experiments.
8. Pass the source tests, installed-package checks, and GitHub CI on Windows and Linux. Save the records, counterexamples, and source references.

## What happened

The 0.3 runs met those requirements at the time. The [archived manifest](results/product/manifest.json) identifies the tested source as `c82bc80`. The later commit `32dde2b` corrected where a test injected a fault. [CI passed on both platforms](https://github.com/NoctilumeDev/test/actions/runs/47856681627).

The final package produced nine local attempts. The [Windows demo](results/product/installed-windows-demo.zip) and [Linux experiments](results/product/installed-linux-domains.zip) include the results and the checks on the files after export. See the [experiment guide](docs/en/examples/index.md) for the scope of each experiment.

This work predates the proposed comparison of records across systems, the new reports, and the study of whether readers understand them.

## Limits

Yanji controls its own export command. Users still rely on the host, the chosen checks, and the agreed requirements. A program with full access to the same account can change the records or copy files outside that command.

A file hash can reveal a change. It cannot tell us whether a check asks the right question. The experiments cover the stated cases only. To find out whether reviewers spend less time overall, we still need a comparison with real users.

<details>
<summary>How we built and tested 0.3</summary>

1. Agreed on the v1 requirements format, the command protocol, and how to read task state.
2. Converted requirements into plans for the existing M evaluator and reused [R1's checklist rules and counterexamples](R1_REUSE.md).
3. Added file snapshots, task history, external check tools, and the agent's repair loop.
4. Added export, packaging, examples, and instructions.
5. Exercised the workflow with edited reports, missing items, stale results, interrupted processes, and experiments in several fields.
6. Matched the installed package and CI results to the source revision and recorded the limits before delivery.

</details>
