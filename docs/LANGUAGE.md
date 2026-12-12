# How to write a report people can use

[简体中文](LANGUAGE.zh-CN.md) · [Home](../README.en.md) · [Read a report](en/reporting.md)

A reader should be able to explain the outcome without asking an agent to interpret the report. Apply this requirement to the home page, documentation, task confirmation, command help, reports, errors, examples, comments, and every step that leads to the original evidence.

## Give each language a complete path

Write each page and report in one language. Link to its counterpart. Keep navigation, commands, examples, explanations, and error recovery in the reader's language. Write English as you would explain a problem to a colleague. Use everyday Chinese for Chinese readers. Avoid word-for-word translation, academic prose, bureaucratic filler, stock AI phrasing, and repetitive caveats.

Use one set of facts and checks for both languages. The explanation can differ in wording and order. Preserve quantities, units, dates, time zones, versions, conditions, exclusions, uncertainties, failures, and decisions. Never turn a claim into a verified fact while translating it. Keep original user text, logs, machine fields, and status values intact. Label them clearly if their language differs from the interface.

## Let readers choose how much to inspect

1. **Result.** Name the task and give the outcome. Put important failures, conflicting records, unknowns, scope limits, and any decision the reader must make here. A diagnostic report must say what was diagnosed and whether a repair was checked.
2. **What supports it.** Explain the expected and observed outcomes in ordinary words. For example, if the records show that a transfer of 125 debited the payer by 250 and produced two entries, say so. A failed check alone cannot establish those amounts.
3. **Original records.** Give readers the exact check, run, version, and time when available. Identify what each timestamp measures. Link to the relevant raw records, database, logs, and files. Keep IDs and hashes available for exact comparisons. If a report travels in an archive, include working links inside the archive.

A command that runs checks should say what ran. A saved report should make clear that it describes a past run. A request time tells us when someone asked for the check. It cannot tell us when the tool observed the result.

## Say only what the records support

| What the records show | What the reader should see |
| --- | --- |
| Evidence is missing | We don't have enough evidence yet. |
| The task's end is unconfirmed | We don't know whether the task has finished. |
| The files changed after the check | The files changed. Check them again before delivery. |
| The same check has two different recorded results | Verification returned FAIL, but the delivery system received PASS. |
| The program failed and a separate record confirms delivery | The program failed its acceptance checks but was delivered anyway. |

Keep necessary terms such as PASS and FAIL when they help the reader compare records. An inconsistency can establish that two records disagree. It cannot establish who changed them or why.

A booking example shows the difference between the three levels. Start with “The same seat was booked twice for the same time.” Explain that the second request moved the timestamp by 1 millisecond and the system accepted the overlapping booking. Let the reader open both requests, the booking records, the code version, and the logs. This example illustrates wording only. The project has not run this booking experiment.

## Review the result

Use the same records in both languages. Include a pass, a failure, work still in progress, missing evidence, conflicting results, a diagnosis without a repair, and a file changed after export. Check that the reader can distinguish each of these facts.

- A check can finish and still lack evidence. PENDING means we cannot yet confirm a pass.
- Every check can have a result even when some fail. Separate required checks from predictions used to compare possible causes.
- A diagnosis can pass while the program still fails.
- Permission to deliver, actual delivery, and the current contents of the exported files each need their own evidence.
- Missing records leave gaps. A past pass applies to the version that was checked.

Ask readers who did not write the report to explain the goal, progress, failures, unknowns, and decisions in their own words. Use a pilot to set time and accuracy targets. Before the formal study, have an independent reviewer fix the expected answers and scoring rules. Use fresh cases and keep the rules fixed after seeing results.

Automated checks can find missing facts, inconsistent outputs, broken links, or changes to stored files. A word list can flag a sentence for review. Only a reader study can show how well people understand it. That study is still pending.
