# Rules borrowed from R1

R1 is part of upstream VeriTrail. This product reuses some of its rules and failure cases, not its runtime or permission system. The extracted M files and `UPSTREAM.json` remain unchanged.

The four main rules are:

1. List the required checks before running them. Do not count only the results a tool chooses to return.
2. Rebuild that list from the saved requirements on every evaluation. Do not trust an old report's claim that all checks ran.
3. Match each result to the exact candidate, requirements, tools, task, and attempt.
4. Keep failed items. Deleting them and recalculating file hashes must not turn a failure into a pass.

## How the product uses these rules

Every declared requirement stays on the list, including prerequisites and checks that compare results from different tools. A report cannot omit an item or count it twice.

A number in a response does not prove that a tool measured it. The tool must say whether the observation can support a decision. Missing or invalid observations remain unknown. A separate valid observation that shows a failure still counts.

For example, a compiler experiment first compares its baseline program with an independent interpreter. If they disagree, later results that depend on that baseline cannot establish whether the optimization preserved behavior. This does not invalidate unrelated, reliable failures from the same check.

Evaluating every listed requirement is not the same as passing every requirement. Passing the list also does not prove that the list includes everything the user needs.

## What this reuse does not provide

Some R1 checks analyze Python text and import relationships. Those results do not establish runtime behavior. Claims about transactions, compilers, and operating systems still need their own experiments.

This product does not import R1's internal permission tokens, runtime budget management, or publication workflow. Reusing a rule does not grant permission to run or publish anything.

<details>
<summary>Developer reference: fixed upstream source and code locations</summary>

Source: [VeriTrail `227cc93f06d0f02eb00f4651c9168592a1141ff6`](https://github.com/NoctilumeDev/VeriTrail/tree/227cc93f06d0f02eb00f4651c9168592a1141ff6).

The first three paths below are under `plugins/review-attention/src/veritrail_review/` at that commit.

| Location | Rule reused here |
| --- | --- |
| `_review_coverage_ledger_conformance.py:396-460` | An unknown list of required items cannot be called complete. A known list must have no omissions or duplicates. |
| `_negative_world_coverage_authority_recovery.py:1879-1948` | Rebuild expected checks from the original requirements and observations, not from the report being checked. |
| `_review_slice_obligation_domain_values.py:181-240` | Match requirements to exact source, scope, and policy versions; reject duplicate requirements. |
| `plugins/review-attention/tests/test_negative_world_coverage_authority_recovery.py:281-307,526-555` | Removing failures or required items must not pass, even after hashes are recalculated. A second output from the same producer is not an independent check. |

`tests/test_post_r1_expected_knowledge_qualification.py:82-87` limits the original checks: they cannot establish that the system under test is correct or fully covered.

</details>

<details>
<summary>Developer reference: fields and limits in the acceptance engine</summary>

- Contract validation checks the declared list of requirements, not whether it fully captures the user's goal. Nonempty `open_questions` prevent evaluation from starting.
- A top-level `fact_validity` entry must be exactly `true` before M uses the corresponding fact. Numbers, arrays, and objects need this flag too.
- Adapters must invalidate facts whose prerequisites did not hold. A `precondition` obligation does not automatically invalidate every other fact in that check.
- User-declared non-precondition obligations use HARD M assertions by default in v1 and v2. Generated method checks can use other levels; for example, some predictions use OBSERVATION. Binding or integrity failures take precedence. Without those problems, a valid decisive counterexample can produce FAIL even when another part of the attempt is incomplete.
- Version 1 excludes M's unary `exists` operator so that missing valid facts do not become false business assertions. Observe an explicit presence Boolean, mark its validity separately, and compare it with `eq`.
- Contracts accept integer JSON values, not floating-point literals. Command timeouts use integer seconds from 1 to 86400.
- Host evidence reuses the saved request's `created_at` during re-evaluation. This timestamp does not prove that the system was observed again at that time.

</details>
