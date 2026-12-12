# Earlier experiments and what went wrong

[Home](../../../README.en.md) · [Run the examples](index.md) · [Current reports](../../../results/language-review/2026-12-12/README.md) · [简体中文](../../zh-CN/examples/history.md)

Each link points to the files from a particular run. Older paths, command output, tool names and results remain as recorded. A historical pass applies only to the version and environment used for that run. For a new task, run the checks again.

## Transfers, December 7, 2026

A request for 125 debited 250. In a separate test, the recipient never got the money and the payer lost 125. The first fix added a transaction and a unique transfer ID. The team then changed the checker to clean up processes on cancellation and to distinguish “no reading” from “failed check.”

| Compare | What to look for |
| --- | --- |
| [Initial failure](../../../results/2026-12-07/01-initial-failure.zip) and [first fix](../../../results/2026-12-07/02-repaired.zip) | The checks used the same requirements. They recorded FAIL, then PASS. The archives contain tool hashes but lack some tool sources. |
| [Failure after reviewing the checker](../../../results/2026-12-07/03-reviewed-failure.zip) and [pass with the reviewed checker](../../../results/2026-12-07/04-reviewed-pass.zip) | The updated checker still caught the original errors. Both bundles include the tool sources. |
| [Installed run](../../../results/2026-12-07/05-installed-pass.zip) and [file list with hashes](../../../results/2026-12-07/summary.json) | The installed package checked the fix and read back the local export. |

## Three different systems, December 7, 2026

- [Distributed service records](../../../results/cross-domain/distributed-comparison.json). A retry caused a second debit and credit. The fix reused the original transfer ID and continued the in-progress transfer.
- [Optimizer results](../../../results/cross-domain/compiler-comparison.json). The first optimization changed 513 of 1,280 results. With the fix, all 1,280 matched.
- [Linux memory readings](../../../results/cross-domain/operating_system-comparison.json). A child changed its parent's page and could write to a supposedly read-only page. With the fix, the parent's byte stayed at 17 and Linux rejected the write.

**A checker missed a real duplicate credit.** The recipient recorded 250 before a later correction reduced the balance to 125. A checker looking only at the final balance accepted the program. Compare the [incorrect PASS](../../../results/cross-domain/initial-distributed-compensating-before-review.zip) with the [seven runs on Linux](../../../results/cross-domain/final-linux.zip) and their [index](../../../results/cross-domain/final-index.json). The revised checker examined every saved checkpoint and rejected that program. A problem between checkpoints could still go unseen.

The [first Windows installation](../../../results/cross-domain/initial-installed-windows.zip) left a distributed check pending because the launcher and service had different process IDs. The [later run](../../../results/cross-domain/final-windows-reviewed.zip) distinguished the actual service. The Linux memory test still needed Linux.

## Version 0.3, local exports

The installed package caught known faults in all four examples and exported each fixed version. See the [Windows demo](../../../results/product/installed-windows-demo.zip), [Linux experiments](../../../results/product/installed-linux-domains.zip), and [manifest](../../../results/product/manifest.json).

Investigators reproduced a [partially written readiness file](../../../results/product/readiness-counterexample.zip). The original CI run lacked the material needed to confirm that it had the same cause. A [Windows path alias](../../../results/product/windows-path-alias-counterexample.zip) also allowed one directory to appear under two names. Another [test missed its own target](../../../results/product/test-injection-path-failure.zip), so the planned change never happened. Those failures remain separate from the later successful runs.

## Version 0.4, December 8, 2026

The [original requirements change](../../../results/method-controls/baseline-unauthorized-revision.zip) turned a FAIL into a PASS when the expected output changed from 42 to −2 without approval. The program still returned −2. The [later installed run](../../../results/method-controls/windows-installed-evidence.zip) checked the approval process, rejected reuse of a prior approval and kept the original failure.

That run also compared possible reasons for duplicate credits. Only the complete, controlled experiment supported a diagnosis. Missing readings or a flawed setup left the cause unknown. [Review the checks and limitations](../../METHOD_CONTROLS_PLAN.en.md) and [recorded hashes](../../../results/method-controls/SHA256SUMS.txt).
