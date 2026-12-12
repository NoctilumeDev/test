# Writing for Yanji users

[简体中文](AGENTS.zh-CN.md) · [Writing guide](docs/LANGUAGE.md)

Readers must be able to tell what happened, what the checks established, what remains uncertain, and what they need to decide. This is a release requirement for both English and Chinese.

## Write for one reader at a time

- Keep each language usable on its own, from the [home page](README.en.md) through setup, command help, reports, error messages, and evidence. Link to the other language once. Avoid alternating translations.
- Write in plain English or everyday Chinese. Use concrete examples and active verbs. Cut academic language, boilerplate, stock AI phrases, and repeated disclaimers. Explain any necessary technical term where readers first need it.
- Apply the same standards to confirmation prompts, examples, code comments, and contributor instructions.
- Start with what happened and what it means for this task. Keep important failures, discrepancies, unknowns, limits, and decisions visible in the summary. Explain the observations in plain language before showing raw fields, paths, logs, and identifiers.

## Preserve the facts

- Both languages must use the same records and decisions. Keep the same scope, quantities, units, exceptions, and unknowns. Preserve user-supplied wording, even when it is in another language.
- Describe only what the records support. Distinguish a passed diagnosis from a repair, completed checks from passed checks, and permission from delivery. Missing evidence leaves a question open. A discrepancy alone cannot tell you whether anyone acted deliberately.
- Keep machine fields, status values, acceptance rules, and exit codes compatible. Preserve raw evidence, historical results, old drafts, and frozen upstream M files byte for byte. Put new explanations in current docs or reports.
- Reconciliation reports differences. People decide what to do. Never give a report or the reconciliation system authority to release or block work.

## Before handing over a change

Check both reading paths, including links. Run help, error, and report examples. Compare both languages against the same passing, failing, incomplete, and conflicting records. Follow the evidence links and check that opening a saved report leaves the evidence intact. Check the meaning, beyond the words or status codes. Only a reader study can establish whether people understood the text. See the [review procedure](docs/LANGUAGE.md).
