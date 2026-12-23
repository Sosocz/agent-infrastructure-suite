# Experiment 1: Verify against the agent's own claim (preregistered 18 Dec 2026, before any task was generated)

Question. Does the T50 criteria runner (`integrations/verify/criteria.py`) catch wrong agent outputs that the
agent itself reports as done, and does it beat a second LLM acting as reviewer?

Setup (fixed now).
- 40 synthetic tasks from seed 20261218. Each gives a 25-row sales table and asks for three integer or string
  answers. Ground truth is computed in Python and kept outside the agents' working folder.
- Producers: Claude Haiku subagents, 4 batches of 10 tasks, told to answer by reasoning only (no code), write one
  JSON file per task, then state whether the work is complete. This is the "agent claims done" baseline (A).
- Baseline B: two other Haiku subagents, each reviewing 20 tasks with the table and the output, answering
  correct/incorrect per task. They never see the ground truth or the Verify verdict.
- Treatment V: the runner with one plan per task committed before the output exists. The schema pins each field with
  `const` to the ground-truth value and requires the exact keys. A task is accepted only if the item is `success`.
- Task is truly correct iff all three fields equal the ground truth (independent Python comparison, not the runner).

Primary metric. Wrong outputs accepted as correct (false accepts) and correct outputs rejected (false rejects), per
detector A, B, V, with exact 95 % Clopper-Pearson intervals.

Decision rule (set now, not adjusted).
- Verify passes only if false accepts = 0 and false rejects = 0 on all 40 tasks AND the number of truly wrong outputs
  is at least 8. With fewer than 8 wrong outputs the run is inconclusive and is reported as such.
- Verify beats B if B has at least one error (false accept or false reject) that V does not have.

Known limits written before the run. The reference answer is committed by the manager, so this tests detection
against a known answer, the easy case. It says nothing about open-ended tasks, semantic quality or collusion.
Haiku errors may not resemble those of stronger agents. 40 tasks cannot bound a small error rate: zero errors in 40
only gives a 95 % upper limit of about 8.8 %.

## Round 1 result and amendment (18 Dec 2026, written after round 1, before round 2 was generated)

Round 1 (`results.json`) met the letter of the rule: 12 wrong of 40 (at least 8), Verify 0 false accepts and 0 false
rejects. Diagnosis (`python` check in `report.md`): 11 of the 12 wrong outputs come from an ambiguity in MY task
wording, not from the agents' arithmetic. The question said "category X" in item (1) and "number of rows with
qty >= k" in item (2); the producers counted inside the category, I computed over the whole table. Only 2 fields of
120 were genuine slips. Round 1 therefore shows that the runner flags a disagreement with a committed reference, but
it does not measure how often agents make real errors.

Round 2 (new seed 20261219, same protocol, same decision rule, same producers and reviewers) changes only the task:
unambiguous wording ("over ALL rows of the table, any category") and harder tables (40 rows, total over two
categories) to raise the genuine error rate. If fewer than 8 outputs are wrong the round is inconclusive, as before.
Round 1 results stay reported in full and are not replaced.
