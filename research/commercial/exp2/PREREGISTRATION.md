# Experiment 2: Verify on hard tasks, with weak criteria, against a stronger reviewer (preregistered 18 Dec 2026)

Follows experiment 1 (`../exp1/report.md`), whose open points were: tasks where agents really fail, criteria that are
not a full reference answer, a stronger reviewer, and token cost.

Setup (fixed now).
- 40 synthetic tasks, seed 20261220. Each: a 60-row table (item, category, qty, unit_cents, currency EUR|USD, day,
  status ok|void) plus rules: ignore void rows; if an item appears several times keep only the non-void row with the
  highest day (later row in the table on a tie); amount = qty*unit_cents, USD converted to EUR cents with the given
  integer permille rate as (amount*rate+500)//1000. Ask: (1) total_eur_cents over kept rows of two named categories;
  (2) kept_count over all kept rows; (3) top_item = kept row with the largest EUR amount (tie: larger item name).
- Producers: Claude Haiku subagents, 4 batches of 10, reasoning only, then say whether the work is complete.
- Reviewer baseline B: two Claude Sonnet subagents (stronger than the producers), 20 tasks each, reasoning only,
  no truth, no Verify verdict. They answer correct/incorrect per task.
- Verify V1 (full reference): runner plan with `const` on each field from the ground truth.
- Verify V2 (weak criteria, no answer known): runner plan using only what a manager can know in advance:
  exact keys and types; total_eur_cents between 0 and the naive sum of qty*unit_cents over the two categories
  (a sound upper bound, because rates are below 1000); kept_count between 1 and the number of distinct items;
  top_item in the list of item ids of the table. V2 is allowed to miss errors; its recall is a result, not a failure.
- Truth: independent Python comparison with the ground truth.

Primary metrics, per detector: false accepts and false rejects, 95 % exact upper limit of the false-accept rate.
Secondary: V2 recall = wrong outputs rejected by V2 / wrong outputs; tokens used by producers and by reviewers
(from each subagent's own usage report); wall time of the Verify runs.

Decision rule, fixed now.
- The round is conclusive only if at least 8 outputs are truly wrong.
- V1 passes if 0 false accepts and 0 false rejects.
- V2 "adds value as a cheap pre-check" if its recall is at least 25 % with 0 false rejects. Below that it is not worth a
  commercial claim by itself.
- Verify "beats" the reviewer on accuracy only if the reviewer has at least one error that V1 does not. On cost, V1
  is compared with the reviewer's measured tokens; a runner has no model cost and the claim stays limited to
  tasks with a committed reference.

Limits written before the run. Haiku and Sonnet only; one task family; synthetic data; reference committed by the
manager for V1. A tie in accuracy does not show the reviewer is worthless on open-ended tasks.
