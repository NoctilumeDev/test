# R1 rules reused in the product proof layer

Source: [VeriTrail 227cc93f06d0f02eb00f4651c9168592a1141ff6](https://github.com/NoctilumeDev/VeriTrail/tree/227cc93f06d0f02eb00f4651c9168592a1141ff6).
This is reuse of rules and counterexamples, not a direct copy of R1 source or its private authority system. The extracted M files and UPSTREAM.json remain unchanged.

- `_review_coverage_ledger_conformance.py:396-460`: an unknown denominator cannot become complete; a known denominator must be exhaustively partitioned without omissions or duplicates. Here, every frozen contract obligation is mandatory, including preconditions and relations. The proof layer reconstructs that roster on every evaluation.
- `_negative_world_coverage_authority_recovery.py:1879-1948`: reconstruct expected bindings and stages independently of a candidate ledger. The product consumes observations and the frozen contract, never a stored report's declared denominator or verdict.
- `_review_slice_obligation_domain_values.py:181-240`: bind the obligation set to exact source, scope and policy coordinates; reject duplicate obligations. The product binds candidate, contract, tools, task and attempt coordinates into M observation specifications and integrity rules.
- `plugins/review-attention/tests/test_negative_world_coverage_authority_recovery.py:281-307,526-555`: deleting failed items and shrinking the denominator must not pass even after recomputing hashes; a producer's projector must not become its own independent Oracle. Product tests preserve missing obligations and rederive the ledger after a stored projection is altered.

The first three source paths are under `plugins/review-attention/src/veritrail_review/` at the fixed commit above. Their ownership tokens, live budget contexts and private publication machinery are not imported.

## Boundaries

The existing expected-knowledge qualification explicitly disallows DUT correctness and coverage authority (`tests/test_post_r1_expected_knowledge_qualification.py:82-87`). R1's bounded Python lexical/import facts are not runtime facts. No product claim upgrades them into transaction, compiler or OS behavior.

Contract validation establishes a declared denominator, not universal sufficiency of the human goal. Open questions block execution. Missing checks or facts whose top-level `fact_validity` is not exactly `true` remain unknown; numeric and structured facts need validity too. Valid siblings remain available as counterexamples.

Adapters must invalidate facts whose domain prerequisites did not hold. Contract `precondition` obligations supply global sufficiency; they do not automatically invalidate every other fact in that check. This preserves independent valid failures, including failures observed before a later tool error. A compiler baseline mismatch, for example, must make the adapter's dependent semantic facts invalid.

All non-precondition obligations are HARD M assertions. M integrity failures take precedence over decisive failures; an independently valid counterexample can still fail an incomplete attempt. Complete coverage of the declared roster is not itself PASS or proof that the roster captured every unstated requirement.

Version 1 excludes M's unary `exists` operator: missing invalid facts must not be converted into false assertions. Observe an explicit presence Boolean with independent validity and compare it using `eq`. Contracts support integer JSON values, not floating-point literals. Command timeouts are integer seconds from 1 to 86400.

The frozen request's `created_at` anchors host evidence time. Re-evaluation reuses that coordinate rather than inventing a new capture time and new evidence identity.
