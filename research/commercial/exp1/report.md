# Experiment 1 report: Verify against the agent's own claim (18 Dec 2026)

Protocol and decision rule: [PREREGISTRATION.md](PREREGISTRATION.md), written before any output existed. Code: `gen.py`,
`measure.py`. Raw results: `results.json` (round 1), `results-round2.json` (round 2). Producers and reviewers were
Claude Haiku subagents of this session, by reasoning only. The Verify verdicts come from the real T50 runner
(`integrations/verify/criteria.py`, one committed plan per task). The truth verdict is an independent Python check.

| | Round 1 (25 rows, ambiguous wording) | Round 2 (40 rows, unambiguous wording) |
|---|---|---|
| Tasks | 40 | 40 |
| Truly wrong outputs | 12 | 0 |
| A: agent says "done" | 12 false accepts (it claimed done on all) | 0 |
| V: Verify | 0 false accepts, 0 false rejects | 0 false accepts, 0 false rejects |
| B: Haiku reviewer | 0 false accepts, 1 false reject | 0 false accepts, 0 false rejects |

## What round 1 shows, and does not show

- Verify rejected all 12 wrong outputs and accepted all 28 correct ones. The agent's own claim was wrong 12 times out
  of 12 failures, since it always reports completion. The LLM reviewer also caught all 12, but wrongly rejected one
  correct output (t17).
- Diagnosis afterwards: 11 of the 12 wrong outputs were a disagreement over the wording of MY question. The producers
  counted inside the named category; I computed over the whole table. Only about 2 fields out of 120 were real
  slips (1 wrong total, 1 wrong top item). So this round proves the runner flags any deviation from a committed
  reference, in both directions, and that an ambiguous brief produces confident, wrong "done" claims. It does not
  measure how often agents really err.
- Useful side finding: committing the criterion before the work exposed the ambiguity. A self-report would have
  hidden it. Several producers even stated their interpretation in their final message, yet reported completion.

## Round 2

Unambiguous wording and longer tables gave 40 correct outputs out of 40, so no wrong output existed. Under the
preregistered rule (at least 8 wrong outputs) this round is **inconclusive** for the primary question. It does show
that for this task family, a Haiku agent computing by hand is right on 40 of 40; with zero events the 95 % upper limit on
its error rate is about 7 % (rule of three, 3/40).

## Honest conclusion

- No evidence yet that Verify adds value for tasks that agents get right. Nothing here shows a case where Verify
  caught a real error that the agent or a reviewer would have missed: the reviewer matched Verify on every wrong
  output of round 1.
- Evidence that Verify is reliable on a known reference: 0 errors in 80 verdicts over two rounds, and the failure
  path was exercised by 12 real rejections.
- The reference answer is committed by the manager, so this is the easy case. The product's value is highest where
  agents err more often or silently, and where the manager can commit a check without a full answer (schema,
  invariants). This experiment did not test that.

## What would make the next round informative

1. Harder or open tasks where agents really fail 10-30 % of the time (long arithmetic, large inputs, multi-step data
   cleaning, tasks with side effects on files), with a stronger or equal reviewer, not only Haiku.
2. Criteria that are not a full reference answer: schema plus invariants (totals add up, ids unique, ranges).
   This is where a manager can verify without knowing the result in advance (P-V6-04).
3. Reviewer cost: record tokens for A, B, V. Verify runs offline in about one second per task at no model cost,
   the reviewer used about 140k tokens per 20 tasks, which is the real commercial argument if accuracy ties.
4. A larger sample (200+) to bound the false-accept rate below 2 %.
