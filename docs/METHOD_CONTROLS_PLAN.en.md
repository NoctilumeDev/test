# How Yanji 0.4 checks a diagnosis and changes to requirements

[Home](../README.en.md) · [User guide](en/product.md) · [中文版](METHOD_CONTROLS_PLAN.md)

Version 0.4 added two capabilities. It uses controlled experiments to check an explanation for a failure. It also lets a designated operator approve changes to the requirements. Work started from `22b889931332cfaae8b07a1244b9f31261cde923`. The [experiment guide](en/examples/index.md) and [archived Windows run](../results/method-controls/windows-installed-evidence.zip) cover the results.

People still decide whether the requirements capture what they want. The deployment system still controls production releases. See the [revised reporting draft](SEMANTICS_REVIEW_v2.0_REWRITE.en.md) for the next proposal.

## Checking a possible cause

Before the experiment, name the condition to change, what must stay fixed, how many times to repeat the test, and how far the conclusion can go. Check what actually happened during each run. Save the observations for the existing evaluator. A tool's claim that it kept every condition fixed or an agent's explanation of the problem cannot replace those observations.

List each competing explanation in advance. For each one, specify what it predicts and what direct evidence would support it. Ruling out some alternatives does not establish the one left over. A successful diagnosis also leaves the repair as a separate task.

The plan called for checking what happens when another variable changes, the control group is missing, the planned change never happens, a round is skipped, or the records belong to a different task. Other cases include two explanations making the same prediction, missing direct evidence, and a confirmed problem alongside an unrelated gap in the records.

## Changing a requirement

Changing the program and changing the requirements need separate records. Compare the original requirements with the proposed ones, identify the tools that would run, and show each change. The operator registered for the task must approve those changes before the new requirements take effect.

Call out every removed requirement, lower threshold, replacement tool, and reduction in scope. Reusing an ID can conceal a change. Keep the original requirements, the earlier failures, and the reasons for the correction. Passing the revised checks cannot establish that the old requirements were met.

The plan included missing approval, a wrong key, an agent approving its own work, expired approval, approval for a different task, an edited proposal, and a second attempt to use the same approval. It also covered replacing a tool at the same path, changing tools after approval, removing requirements, and lowering thresholds. With a legitimate change and valid approval, the user should be able to run the new checks and export the verified files.

The operator must protect the key and the runtime. A program with full file access under the same account could steal the key or rewrite task records.

## How to check the result

Keep the original failures and the runs after the fix. Run the existing tests and the new cases. Use an installed package for the controlled experiments and the full approval workflow. Report source changes, test results, CI results, and release status separately so readers can tell which steps actually happened.
