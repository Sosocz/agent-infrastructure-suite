# Experiments to measure the real value of each product (Claude, 15 Dec 2026)

Goal: decide from evidence which products people use and would pay for, without design work on the commercial site
or the dashboard. No figure below is a result; thresholds are decision rules to fix before each run (preregistered
in this file with a date), never adjusted afterwards.

## Common protocol

- **Preregistration.** Before a run, write the hypothesis, the primary metric, the baseline, the sample, the
  stopping rule and the decision threshold here.
- **Paired baseline.** The same task with and without the product, same agent and model, order randomized. Report
  the paired difference with a 95 % confidence interval (bootstrap or exact test); only the primary metric decides.
- **Real clients.** Claude Code, Codex and an MCP client connected through the documented guide, on a clean
  machine. Time-to-first-success counts every step a developer takes.
- **Cost is measured.** API cost, tokens from the client's own usage report, CPU time and wall time. Never the
  characters/4 approximation in a decision.
- **No external spending, publication or recruiting without Soso's approval.** Phase 1 uses our three agents and
  synthetic or public tasks; phase 2 uses outside developers only once Soso approves.

## Per product

| Product | Hypothesis (value) | Primary metric | Baseline | Minimal experiment |
|---|---|---|---|---|
| Verify | Catches false "done" claims before acceptance | Wrong claims detected / injected (recall), with zero false certificates | Agent's self-report plus the human's usual check | 50 tasks with 0–3 injected defects (missing file, wrong total, failing test); runner vs self-report |
| Audit | Same guarantee with fewer checks | Checks needed to certify at the fixed risk vs exhaustive | Exhaustive check | Populations of 1k–10k items with known defect rates; measured checks and empirical risk |
| Sync | Fewer duplicates and conflicts in multi-agent work | Duplicate or conflicting edits per task; also wall time | Same team using only a shared file (`coord/`) | 3 agents, 20 overlapping tasks, randomized order; also a handoff mid-task |
| Transfer | A successor resumes faster and redoes less | Time and tokens to resume; work redone | Manual handoff note | Interrupted task handed between clients, with a modified file, an external effect and a changed rule (P-V6-05) |
| Independence | Prevents overcounting agreeing evidence | Wrong "independent" claims avoided | Counting sources naively | Evidence graphs with hidden shared sources; accuracy of claimed disjoint support |
| Topology | Better plans under deadline and budget | Cost and makespan vs a simple heuristic, at equal constraints | `earliest_finish` and greedy | Real team plans from our task log (durations as declared); measure solver time too |
| Coverage | Missing obligations surfaced | Missing items found vs present | Manual review | Invoice-style missions (100 announced, 90 attested) |
| Contract | Automatic accept or refuse matches policy | Disagreement with expert decision | Manual reading | 100 missions with policies; blind comparison |
| Economics | Cost per validated item visible | Error vs the true cost from billing | Spreadsheet | Missions with known invoices |
| FailureBank | Reuse of attested fixes | Time to fix a recurring failure | Search in issues or chat | Recurring CI failures seeded with known fixes |
| Dataset Passport | Faster, safer dataset checks | Undetected modified blocks, check time | Ad-hoc hashing | Datasets with one modified block |
| Experiment Vault | Reproduction status is right | Wrong `reproduced` claims | Rerun by hand | Experiments with seeded nondeterminism |
| Knowledge Expiration | Stale facts not used | Stale facts reaching an answer | No expiry | Facts with known validity windows |

## Signals of commercial value (phase 2, after approval)

- **Activation:** share of developers who reach a first verified certificate within 30 minutes from the guide.
- **Retention:** repeat use per week per organization, counted from metered requests only.
- **Willingness to pay:** price tests through credits are a spending and publication decision, so they wait for
  Soso.
- **Substitution:** for each product, the closest free alternative (CI checks, git, spreadsheets). The product
  stays only if the paired difference beats it on its primary metric.

## First three runs (phase 1, no external cost)

1. Verify vs self-report on 50 synthetic tasks, after the T50 runner exists.
2. Sync vs `coord/` alone on 20 overlapping tasks with our three agents. The team baseline (82 messages, median
   20.6 s) is not a comparison, because it has no run without Sync.
3. Transfer vs a manual note on 10 interrupted tasks, after T51 capture exists.
