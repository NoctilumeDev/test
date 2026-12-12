# Inspect a JSON record

[简体中文](../zh-CN/records.md) · [Home](../../README.en.md) · [Read a report](reporting.md) · [Exchange JSON](messages.md)

**Does a passing receipt prove the files arrived?** The receipt lists the files prepared for export. To see what the destination holds now, [check the delivery records](reconcile.md).

Use `records` to make a reading copy of an existing file (`yanji-record-view/1`). To send an assignment, receive a checker’s reply or match it to a specific request, use the [message format](messages.md) (`yanji-message/1`).

After the [transfer demo](getting-started.md), inspect the summary and the receipt separately.

```console
yanji records --input demo-run/summary.json --lang en
yanji records --input demo-run/delivery/receipt.json --lang en
```

`records` reads one JSON file. It explains common fields and includes the original values. It leaves the file alone, follows no references, and runs no checks. Switch to `--lang zh` for Chinese explanations. Both languages keep the same user text, numbers, and decisions.

## Where to look

[Open a real JSON record](../../results/language-review/2026-12-12/en/e04-source.json) · [View the reading copy schema](../record-view.schema.json) · [Compare the delivery report](../../results/language-review/2026-12-12/en/e04.txt)

The original verdict was **FAIL**. Why does that file show nine rules, while the delivery report lists six requirements? The contract has four transfer requirements and two experiment preconditions. Yanji also checks that the tool finished and that the request and attempt IDs match. Both reports show two failures. One transfer charged twice. Another kept the debit after the credit failed.

Start with `description`. Are you reading requirements, check results, or a receipt? Then look at `result` and `missing`. For the full details, find the same fields under `original`.

| Field | What it tells you |
| --- | --- |
| `schema_version` | The display format, currently `yanji-record-view/1`. See `source.record_version` for the input record’s own version, if present. |
| `record_type`, `description`, `language` | The kind of record, what it describes, and the language of the explanations. |
| `source` | The file you opened and any source it names. Neither authenticates the file. |
| `identifiers` | Task, check attempt, delivery ID, or file hashes recorded here. The request’s own IDs appear separately under `request` for comparison. |
| `timestamps` | Times recorded in the file. A receipt and the request it refers to each keep their own creation time. |
| `result` | Results stated in this record. For an acceptance report, compare `checks` with the overall verdict. For the transfer demo, `runs` shows the checks before and after the fix separately. |
| `missing` | `absent_fields` lists key fields usually present in this format but absent here. The view also copies `missing_evidence` and `unresolved` when the report lists missing evidence or undecided checks. |
| `field_notes` | Explanations to use alongside the original fields. |
| `original` | The entire input JSON value, including the original keys, numbers, and text. Use the original file to verify a hash or signature. |

An unfamiliar format gets `record_type` of `unknown`. A stray `PASS` in that file carries no verdict here. A field can be absent, set to `null`, set to `false`, or contain an empty list. The view keeps these cases distinct. An empty list of gaps cannot prove the records are complete.

When you switch languages, only `language`, `description` and `field_notes` change. Commands used by software keep their existing fields. Use `yanji records --input FILE` to read requirements, agent replies, tool records, verdicts and receipts in the same order. Keep the original file.

## How can both hashes match when the verdicts disagree?

Yanji computes a SHA-256 digest of a file or a set of values. A later check compares a fresh digest with the saved one. **First check which record the digest covers and when it was saved.**

| Record | Where the reference is stored | What to compare |
| --- | --- | --- |
| Task history | Each event in `events/` has a `previous_sha256` field | Compare that field with the preceding event's JSON. The first event has no predecessor. Sequence numbers apply to one task. |
| Requirements and evidence | Task history, the request, receipt and file lists for each attempt | Check the version of the requirements, tools, program and evidence that the attempt used. |
| Verdict sent and received | `source_sha256` and `received_sha256` in `DELIVERY_FINISHED` | Hash `source/acceptance-report.json` and `received.json` for the same delivery separately. Each has its own format. Then compare the verdicts inside them. |
| Delivery messages | `message_sha256` in new `DELIVERY_FINISHED` events | Compare the hash of each message file’s exact bytes. The `sha256` inside each message covers [its encoded content](messages.md). The two hashes serve different purposes. |
| Files actually delivered | Program digest in the verification request and export receipt | Give `reconcile --delivery` the original folder. It checks the files and directory listing under `artifact/` and checks the receipt separately. |

Yanji serializes the contract and event JSON consistently before hashing. Key order and spacing do not matter there. For file digests, changing the spacing can change the bytes. Always check the original file. The output of `records` is a separate reading view.

In [experiment E04](../../results/language-review/2026-12-12/README.md), each file matched the digest saved at the end of delivery. Yanji wrote FAIL, yet delivery received PASS. The experiment changed the value between those steps. The two records alone cannot identify who did it or why.

**What this local setup can miss.** Two steps record their own results, but the same host saves both digests at the end. An account that controls all the files could recalculate digests or remove the end of the history. To detect that, operators must keep originals, the latest event number and its digest outside the agent's write access. Reviewers need read access only. Provider records also need to identify who collected them, what they covered and when collection stopped. Local reports cannot establish whether those permissions are in effect.

## Common mistakes

- In an `acceptance_report`, `verdict` gives the decision on file at Yanji. In a `delivery_input`, `m_verdict` gives the decision the delivery system recorded receiving. Keep both if they differ. The discrepancy alone cannot explain what happened.
- In a `reconciliation` report, `result.findings` lists problems and `result.limits` describes what remains unknown. Finding no differences cannot grant a pass or authorize delivery.
- `coverage.complete` can be `true` even if a check failed. Each requirement has a definite result.
- For `yanji-observer/1`, `captured_at` copies the request’s creation time. To find the actual observation time, check the underlying records.
- `sequence` orders events within one task. You cannot use it to order events across systems.
- A passing diagnosis can leave the bug in place. The example only establishes what happened in that experiment.
