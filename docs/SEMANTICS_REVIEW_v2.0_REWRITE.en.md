# How Yanji should report what happened and who could act

[Home](../README.en.md) · [How to read a report](en/reporting.md) · [中文版](SEMANTICS_REVIEW_v2.0_REWRITE.md)

**Design draft, December 10, 2026.** The examples below describe that snapshot. For the current implementation and results, see [delivery review](en/reconcile.md), [record formats](en/records.md) and [the December 12 experiments](../results/language-review/2026-12-12/README.md).

A reader should be able to tell what happened, where the result applies, and what still needs a decision. This draft sets requirements for the documentation, command help, and reports. The rules for accepting work and granting permission stay the same. We still need to see whether people can use the reports on their own.

## What this work covers

1. **Describe the task and record the outcome.** Turn the user's requirements into conditions a tool can check. Keep a record of the run.
2. **Connect the tools that perform the checks.** Say what each tool can measure, what it misses, and how to test the connection.
3. **Compare records across systems.** Compare Yanji's result with what the delivery system received and what it delivered. Identify any missing records and disagreements.
4. **Make reports easy to read and check.** Let readers see the outcome immediately and open the original records to check the account for themselves.

A general agent platform and a new language for writing checks fall outside this work. The system that compares records can report a problem. It cannot approve or block a release. Tools and delivery systems enforce the permissions people set. People can sample the original records, judge whether the report is reliable, and decide how to respond.

## Four rules for every report

**Keep six kinds of information separate.** A claim, a measurement, a requirement, a check result, permission, and an action can tell different stories. If the six categories cannot describe a real case, save the example before proposing a change. The example counts even if the program never flags it as a failure.

**Check permission at the time of the action.** Say in advance who may do what to which object. Record limits, expiry, and revocation. If the records cannot show whether permission still applied when the action happened, report that uncertainty. The tool or delivery system enforces the rule. The report only describes what the records show.

**Have each side keep its own record.** Yanji saves the result before sending it. The delivery system saves what it actually received. Match the records to the same evaluation before comparing them. Copying one return value twice would hide a change in transit. If the delivery system asks for a fresh evaluation, use the original record of that evaluation.

**Show anything that could change the reader's decision up front.** Keep the goal, scope, observed outcome, failures, unknowns, conflicts, permissions, and decisions visible. Readers can expand the technical fields, logs, and diagrams.

## What each kind of record can tell us

| Record | What the reader needs to know | Where the evidence stops |
| --- | --- | --- |
| Claim | Who said what? | A citation identifies the source. The claim may still be wrong. |
| Observation | Who examined which program or file, how, and what did they see? | The record alone cannot establish whether the observation was reliable or met the requirement. |
| Contract | What must happen, what will be checked, and what falls outside the task? | A correctly formatted file can still omit a requirement. |
| Verdict | Which check passed, failed, or remains undecided? | A pass alone grants no permission to release. |
| Authorization | Who gave whom permission to act, on what object, and under which limits? | Permission alone tells us nothing about whether the action happened. |
| Action | Was the action requested, started, partly completed, or finished? | A request may go unfulfilled. An action can happen without permission. |

When translating a request into checks, show the user's goal alongside what the tool will actually test. Preserve quantities, units, objects, times, exceptions, and open questions. List any requirement the tool cannot check yet. Let the user decide what to do about it.

Approval applies to a specific version of the requirements and the meaning of its checks. Earlier permission can cover later changes only within the agreed limits. A plain-language explanation of a machine rule helps review it, but cannot establish by itself that the translation was accurate.

## How Yanji decides whether the work passed

Yanji's existing evaluator, M, checks the following conditions in order.

1. **Can we rely on these records?** If the files or records disagree, a rule cannot be evaluated, or an integrity check fails, report that the result is inconclusive.
2. **Did any required check establish a failure?** For example, the same transfer went through twice after a retry. Report the failure even if records for an unrelated check are missing.
3. **Do we have enough evidence to confirm a pass?** Checks may still be running, required records may be missing, or a prerequisite may be unmet. Say which one applies if the records show it. A pending result alone does not tell us whether execution finished.
4. **Did the work meet the agreed requirements?** Only then report a pass. Identify the task, version, and conditions it covers.

Keep unknowns separate from confirmed failures. A command can exit normally after producing the wrong result. Report diagnosis, repair, and export separately so readers can see what a pass covers.

<details>
<summary>How the report maps to existing data</summary>

The [M evaluator](../src/veritrail/acceptance_evaluation.py) checks for `INCONCLUSIVE`, `FAIL`, `PENDING`, and `PASS` in that order. This order tells us which condition takes priority. The reporting layer uses M's decision.

The six categories are `Claim`, `Observation`, `Contract`, `Verdict`, `Authorization`, and `Action`. They describe what information means. They require no new services or numbering systems. The existing `contract` file holds the requirements, Evidence and raw materials hold observations, M's report holds the verdict, and events and receipts record actions.

The method report uses `SUPPORTED`, `REFUTED`, `UNKNOWN`, and `AMBIGUOUS` for the explanations listed before the experiment. Task status, export status, and M's verdict remain distinct. Preserve the existing field names and original records.

A source label, a hash, or a filename cannot establish trust on its own. Check where the system wrote each record, who could change it, and how readers can retrieve it independently. An external audit can help. Other forms of evidence can also serve that purpose, and an audit cannot guarantee every run.

</details>

## What the reader must see

These are acceptance requirements for Chinese and English. They apply to command help, errors, reports, documentation, examples, and code comments.

- **Lead with the outcome.** Say who did what and what happened. Readers should understand it without learning internal status codes.
- **Keep useful technical terms.** When `PASS`, `FAIL`, or a field name matters, explain what it means for this task.
- **Describe the problem and what comes next.** Identify failures, unknowns, missing information, and decisions only a person can make.
- **Give the scope and time.** Identify the version of the program or files, the applicable requirements, what the checks covered, and how current the records are.
- **Keep failures and gaps visible.** A check can finish and fail. Preserve earlier failures after a later pass. Say whether the code, requirements, or tools changed and which earlier problems remain unexplained.
- **Separate checks from permission and action.** A report must distinguish passing checks, gaining permission to release, and actually releasing the files. A recommendation grants no permission.
- **Make the evidence easy to follow.** Give the reader enough information to decide, then let them open full logs, fields, source locations, and technical diagrams. Say what evidence is missing. A link alone cannot fill that gap.
- **Tell the same story in both languages.** Use everyday Chinese and direct, concise English. Explain essential terms on first use. Preserve the result, limits, unknowns, and next steps in each language.

Show when the report was generated, when the system last read the records successfully, and how far it got with each source. The first two times can coincide and still describe different events. If updates stop, arrive late, fail, or run into a permissions problem, report that and show the last successful read. If the cause or the latest state is unknown, say so. Keep the date and time zone on old reports so a past success cannot look current.

An agent may add context. Label who supplied it and preserve the original decision. Readers should be able to understand the report without asking a second agent to explain it.

## Examples of what a report should say

These examples show the intended wording. They make no claim that the proposed reporting features have passed their checks.

**Only the diagnosis passed**

> The experiment showed that this program credits the account twice when the same notification arrives twice. The diagnosis passed. We compared only the two explanations listed in advance. The program still has the bug. Please decide whether to schedule a fix.

**The two systems disagree**

> **The files were exported even though they failed the checks.** Yanji recorded FAIL, but the delivery system received PASS for the same evaluation. We don't know where the result changed. Please decide what to do with the exported files. You can open both original records.

This example assumes those are the only records available. If an investigation has already located the change, report where it occurred.

**A required record is missing**

> One round has no recorded result. We can't confirm whether this requirement passed. The missing record alone doesn't tell us whether the program is faulty. Find out why the record is missing and rerun the round if needed.

**Updates stopped**

> We last read the records successfully at 14:20 on December 10, 2026, Beijing time (UTC+8). Later reads failed. We don't know what happened after that. Please check the read permissions. The results below are from the last successful read.

## How to check whether readers understand the report

Start with people who would use the product. They should find enough information in the report to make a decision without studying the source code or the entire field. They may open the original records. A second agent or a facilitator must not supply the answer.

When comparing old and new reports, use cases of similar difficulty and vary the order so a reader cannot rely on remembering an earlier answer.

| Case | What readers should be able to explain on their own |
| --- | --- |
| A normal pass | What passed, where the result applies, and what remains unproven. |
| Yanji recorded a failure and the delivery system received a pass | Where the records disagree and whether the files were actually exported. |
| Required records are missing | What is still unknown and why the gap proves neither a pass nor a defect. |
| Checks passed without release permission | What the checks establish and which actions still lack approval. |
| A failure followed by a pass | Which version ran each time, what changed, and whether anyone explained the original failure. |
| Updates stopped or a read failed | How current the report is and why later events remain uncertain. |

Count four mistakes in particular. A reader might trust something nobody checked, treat a limited pass as proof of overall correctness, confuse a pass with permission, or assume an approved action happened. Also record whether readers spotted failures, conflicts, and unknowns, how much time and help they needed, and how hard they found the task. Opening the records is allowed. Accuracy matters more than speed.

Test both languages, including help and comments. Automated checks can flag an omitted field. Only readers can show whether the explanation makes sense.

Use a pilot to improve the report and set targets. Before the formal study, fix the report version, participant criteria, case selection method, answer key, pass threshold, permitted assistance, time limits, and stopping rules. The pilot still needs to establish the thresholds.

Someone who did not tune the report must write or review the answers in advance using the requirements and original records. Copying the report's wording into the answer key would defeat the test. Label an author's own review as a self-check. If a question requires specialist judgment, the report should say so. Give credit when someone correctly says the available evidence is insufficient.

Reserve fresh cases for the formal study. Count withdrawals, timeouts, requests for help, and unfinished attempts under the rules set in advance. Changing an answer or lowering a threshold after seeing the results cannot turn that run into a pass. Keep it and start another run under the revised rules.

Count the hours spent writing reporting rules, preparing explanations and examples, maintaining them, and reviewing the results. Shifting work from one reader to another does not reduce the total cost.

<details>
<summary>For integrations · Which records must match?</summary>

For every comparison, agree on how to identify records for the same event, which fields and rules to compare, how many records to expect including retries or split actions, and where observation starts and ends. Point to a specific version of each record. A path whose contents may change is insufficient. If the rule or the necessary evidence is missing, report that the comparison is still open.

| Records to compare | What to check | What existed at the time of this draft and what was missing |
| --- | --- | --- |
| Claim and requirements | Which requirement does the claim address? What remains unchecked or uncovered? | Some links exist. Matching each part of a free-form request still takes work. |
| Requirements, observations, and decision | Do the required checks, files, tools, usable observations, and decision rules correspond? | The main workflow checks these relationships. Some facts still need a direct link to their original records. |
| Original decision and decision received | Match the evaluation first. Then compare the agreed fields using the agreed conversions. | Yanji keeps results and receipts. Both ends still need to save and reference their own records. The two JSON files may legitimately differ byte for byte. |
| Permission and action | Did permission cover the actor, action, target, conditions, and stage of execution at that time? | Approval for changes to requirements offers an example. The full links to execution and publication remain open. |
| Tool request and execution | Was the request denied, executed once, split across several operations, or retried? | The host records top-level calls. Tracking them across tools remains open. One request may lead to several executions. |
| Action and observations | Do the request, receipt of that request, start, finish, partial results, and any later check of the outcome refer to the same action? | Some records exist. The full sequence still needs to be connected. |
| Checked files and exported files | The current export must be a complete copy. If a workflow transforms the files, define the transformation and the version to check in advance. | Local export compares file contents byte for byte. Independent inspection of delivered files depends on the integration. |
| Expected and actual records | Identify extra, missing, duplicate, late, and unreadable records using the expected counts, sources, and closing conditions. | Yanji counts the required checks. Comparing the full record of actions remains open. |

The following cases affect how a report should describe the evidence.

- **An unmatched record may still be in transit.** That alone cannot establish disagreement. Define when observation ends and how late arrivals count. An arbitrary delay cannot tell us whether every record arrived.
- **One evaluation can lead to several exports.** Sending the same files to two destinations means two actions. Existing event IDs can link them, but a single event rarely describes the whole operation.
- **Keep the original result of each reevaluation.** At this baseline, `evaluate(..., output=None)` returns its result in memory. The files from the first attempt cannot stand in for that later result. The host should keep it without changing M's decision rules.
- **Two files can share one compromised source.** Capture the original result before conversion or transmission and the received result where the delivery system actually uses it. Record where each copy lives, who writes it, how it is protected, and which failures those protections can expose. Someone who controls the whole host may change both copies.
- **Check permission at the stage the policy specifies.** Define expiry, when revocation takes effect, and how to treat requests already accepted or in progress. Record the permission the system actually used. If publishing requires approval at the moment of publication and revocation demonstrably took effect earlier, report the unauthorized release. Timestamps from separate machines alone cannot establish that order.
- **A failed command may leave real changes behind.** Look for temporary files and partial publication. Distinguish a missing completion record, a file that could not be found, denied access, and a failed read. The system comparing the records must neither remove files nor retry the action.
- **Times and sequence numbers have limits.** Keep the request time. Where the source allows, also record the event time, observation window, and time of receipt. Label unknown times. Matching a request with its response can establish order. Clocks from separate sources cannot do that alone, and consecutive numbers do not rule out unrecorded actions.
- **Show what each source can see.** Match its identity to the incoming channel or verified credentials and retain the configuration. Describe the stages it covers, what may be missing, and how to recognize a finished or interrupted stream. If a provider cannot observe a step, report the gap. Another party's account of its own actions cannot supply independent confirmation.
- **Decide what to look for before reading the results.** Use registered actions, integration agreements, and independently visible records to build the checklist. Name each source read, the last record processed, and any read failures. Without a complete list of actions, limit conclusions to the observed subset. Include unexpected files and records with no matching action.
- **Keep a path back to each original.** Record which material supplied each fact and how it was extracted, including the extraction method's version. Keep separate hashes for the original, the redacted copy, and the converted copy. Say how missing or hidden content affects the decision. Never imply that someone checked material they could not see.

The deployment must keep write permissions separate, prevent the agent from editing the records, give the comparison system read-only access, and protect keys. Check effective permissions and the results of controlled fault injection. Extra fields and hashes cannot enforce those boundaries. This design does not require another permanent monitoring system.

</details>

<details>
<summary>For developers · What the existing fields actually mean</summary>

| Field | How to read it |
| --- | --- |
| `goal / scope / assumptions / exclusions` | These fields still contain mostly prose. Some statements may have no executable check. |
| `obligation.statement / left / operator / right` | Review the wording alongside the comparison it runs. A well-formed expression can still check the wrong thing. |
| `task_id / attempt_id` and hashes | These link a local task, a check attempt, and the files checked. They cannot establish the identity of a provider instance or distinguish individual deliveries. |
| Host `coverage.complete` | Every listed item has a PASS or FAIL. Failed items count as evaluated. This says nothing about whether every item passed, every operation finished, or every record arrived. |
| `coverage` in Evidence produced by Yanji | `execution_complete` supplies COMPLETE or PARTIAL for the registered check. This does not tell us whether the system captured every tool call or cloud event. |
| `fact_validity` | M uses a top-level fact only if its validity flag is exactly `true`. The fact itself can be false or hold another value. An invalid observation must not become a business failure. A tool's own validity flag cannot establish its trustworthiness. |
| `captured_at` in Evidence produced by Yanji | For repeatable evaluation, Yanji copies `created_at` from the saved request. This supplies neither the observation time nor the time of receipt. It cannot establish freshness. |
| `events.sequence` | Append order within one local task's event stream. It establishes neither a global order across sources nor a complete account of all actions. |
| `source / collector_role` | These are names and roles. A source called cloud may run locally. Different names can point to the same source. |
| `raw_evidence`, hashes, and the receipt inventory | They identify what was kept. The raw evidence list can be empty. A fact may lack a link to an original observation. |
| `m_verdict / execution_status / task status / method status` | Keep the acceptance decision, execution progress, task status, and diagnosis separate. One success flag would lose information. |

Use the relevant field's own definitions for counts, amounts, permissions, and program behavior. Record the version of those definitions, the units, and the conditions under which they apply. Keep the current limits on numeric precision. If a real case cannot be expressed, identify the smallest change that would cover it.

</details>

<details>
<summary>For reviewers · Which cases already have evidence?</summary>

The table preserves the case numbers and progress recorded in the earlier draft. Rewriting this document did not rerun the experiments or establish that readers understood the new reports.

| Case | What the report must preserve | Evidence or work still needed at the time |
| --- | --- | --- |
| E01 | Every item has a result, but some failed. | The existing counting code shows the distinction. |
| E02 | Request creation time cannot stand in for observation time. | Source code and timestamp tests exist. |
| E03 | Clocks and IDs from two sources cannot establish a complete sequence. | A test across sources is still needed. |
| E04 | The evaluator failed the program, the host returned a pass, and the same faulty file was exported. | Local fault-injection records were kept outside the repository. |
| E05 | Two destinations mean two exports even when both use the same evaluation. | The interface allows it. Reporting still needs testing. |
| E06 | Writing the export receipt failed and left a temporary file behind. | Local fault-injection records were kept outside the repository. |
| E07 | The diagnosis passed while the bug remained. | A diagnosis example exists. |
| E08 | The requirement forbids duplicate credits, but the expression checks something else. | The case was designed but had not run. |
| E09 | A value lacks a valid flag or comes from an earlier attempt. | Tests are defined. |
| E10 | A later pass follows a failure. The program or requirements may have changed. | Historical records exist. The reader-facing presentation still needs testing. |
| E11 | Collection stops, a read fails, or an unexpected file appears. | Tests remain open. |
| E12 | Permission was unused, checks passed without release permission, or someone acted after revocation. | Tests remain open. If order is uncertain, preserve that uncertainty. |
| E13 | The two decisions agree, but the exported file differs from the one checked. | Still to test separately from E04. |

The repository includes tests for [acceptance](../tests/test_product_proof.py), [processes](../tests/test_product_processes.py), [diagnosis](../tests/test_product_method.py), and [storage](../tests/test_product_store.py). Their presence alone cannot establish that these reports passed review.

The local materials for E04 and E06 were kept under `yanji-boundary-probes-20261210/verifier-failures/`. The E04 case `silent-constant-pass` / `attempt-0002-db42ad81` retained the evaluator's `acceptance-report.json`, the host's `result.json`, the export `receipt.json`, and the exported file. E06 retained the temporary file and `fresh-readback.json`. For a portable test case, start with the originals, redact sensitive content, keep hashes, and distribute the resulting materials so others can check them on another computer.

In E04 the experiment repeatedly changed `m_verdict` to PASS in the return value of the host's `workflow.evaluate`, during the first evaluation and later rechecks. M recorded FAIL. The exported file was the faulty file M checked. We know where the experiment injected the change. There is no evidence here that anyone replaced the file, the unmodified product spontaneously returned the wrong decision, or an agent defeated isolation. E13 addresses file substitution and needs its own test.

</details>

## What remains before sign-off

First, review this draft for clarity and accuracy. To complete the four areas of work, show a real integration, normal and exceptional cases, original records a reader can inspect directly, and the results of a reader study scored under rules set in advance.

This draft does not automatically add features, providers, or fields of application. Identify anything still unimplemented or untested. Keep the original requirements, previous failures, earlier reports, and rejected drafts.

Providers supply records, protect identities and access, and describe what they cannot see. Community members and specialists can write connectors and checks. Each needs a stated purpose, operating conditions, and examples that show how to test it. We check whether the integration does what it claims. People retain control of goals, permissions, trade-offs, and responses to problems.

<details>
<summary>Source files and version used for this draft</summary>

The baseline is `yanji` 0.4 at commit `767cab76359636db06601a61806e560c4c2faddd`. Field definitions come from [contract.py](../src/yanji/contract.py), [proof.py](../src/yanji/proof.py), [store.py](../src/yanji/store.py), [command_adapter.py](../src/yanji/command_adapter.py), [workflow.py](../src/yanji/workflow.py), and [delivery.py](../src/yanji/delivery.py).

Future formats should point to a specific version of the records they use. If older records lack a link, say which comparison cannot be made. Preserve prior M results and the strict set of keys allowed in `metadata.veritrail_observation`. This draft leaves the new data format open and introduces no new runtime protocol.

</details>
