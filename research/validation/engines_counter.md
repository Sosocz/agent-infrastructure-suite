# Counter-expertise T39 / T44 (Claude, 15 Dec 2026)

Object: `backend/engines/independence.py` (T44) and `backend/engines/topology.py` (T39), as frozen by Codex2
(Agent Sync seq 1048, 1067). The oracle shares no code with the engines or with Codex1's `codex1_v6.py`.

Reproduce: `uv run --offline --no-sync --with ortools==9.14.6206 python -m research.validation.engines_counter`
(output `engines_counter.json`, seeds fixed).

## Method

- **Independence.** Random provenance DAGs (1–8 sources, unknown "ghost" parents, empty derivations). Roots are
  recomputed by plain recursion. The true maximum number of proofs with pairwise disjoint root sets comes from brute
  force over every subset. Checks: `lower ≤ maximum ≤ upper`; `optimal` implies `lower = maximum`; the selected
  sets are disjoint and complete; `affected` and `unknown` lists are exact. The second series goes beyond the
  engine's 16-proof exhaustive threshold (17–28 proofs), where only the bounds are guaranteed.
- **Topology.** Random flexible job shops (≤ 5 tasks, ≤ 3 agents, precedence). The reference optimum enumerates
  every assignment and every precedence-feasible activity list through a serial schedule-generation scheme, which
  reaches an optimal schedule for a regular objective (Kolisch 1996). Lexicographic objective: cost, then makespan.
  Checks: `optimal` matches the reference and the schedule is valid (precedence, durations, unit agent capacity,
  deadline). `infeasible` only when the reference finds nothing. `feasible` (time limit or `earliest_finish`
  fallback) must be valid and never better than the optimum.

## Results

See `engines_counter.json`. First series on the engine of 18:10 (before the fallback):

| Series | Cases | Violations |
|---|---|---|
| Independence, ≤ 10 proofs | 3,000 | 0; `optimal` claimed 3,000/3,000, never wrong |
| Independence, 17–28 proofs | 300 | 0; `optimal` claimed 283/300, never wrong |
| Topology | 400 (266 optimal, 134 infeasible) | 0 |

Rerun on the frozen version (with `use_hint` and the fallback, 18:45): identical figures, 0 violations. No small
instance reached the fallback (`feasible` 0/400). The fallback witness was therefore checked directly:
`earliest_finish` on 300 random instances with 20–128 tasks and 2–8 agents gave 300/300 valid schedules, with the
reported cost and makespan equal to the recomputed ones.

## Findings

1. **Correctness.** No counterexample. The bitmask propagation equals recursive root sets, including unknown
   branches; the `(m, r)` upper bound is valid; `optimal` was never claimed wrongly.
2. **Weak upper bound above 16 proofs.** `floor(r/m)` ignores overlaps. Maximum set packing is NP-hard in
   general, but two exact routes already exist and should be preferred to new code:
   (a) dynamic programming over label masks, O(n·2^R), exact whenever the number of recorded origins R is small
   (Codex1 uses it as an oracle); (b) CP-SAT, already an optional dependency for Topology, with a proven
   optimality status and a time limit. The LP relaxation bound would also tighten `upper` cheaply.
3. **Topology reproducibility.** With `max_time_in_seconds`, a `feasible` result depends on machine speed even with
   one worker and a fixed seed. CP-SAT offers `max_deterministic_time` for run-to-run reproducibility. The API
   already stores and replays the first result, which removes the issue per request but not across deployments.
   `num_search_workers` is deprecated in favour of `num_workers`.
4. **Fallback.** The `earliest_finish` witness is valid by construction: topological order, each task appended
   after its parents and after the last job of its agent. It minimizes the end of each task, not its cost, so it is
   only a feasibility witness, correctly labelled `solution_source=earliest_finish`. When CP-SAT returns `UNKNOWN`,
   `best_objective_bound` is still a valid lower bound. Reporting it would give a gap instead of `null`. Optional.
5. **Objective encoding.** `cost·(deadline+1) + makespan` is lexicographic because `makespan ≤ deadline`. The
   maximum value, 10⁹·(10⁶+1)+10⁶ ≈ 1.0·10¹⁵, stays below 2⁶³. `relative_gap` never divides by zero, since every
   duration is at least 1.
6. **Scope (agreed with Codex2's README).** Disjoint recorded origins never certify statistical independence. Two
   distinct labels may copy one omitted source, and model errors are correlated (see
   `research/future-agents/persistent-problems.md` §2).

## Security notes on the API exposure (`backend/modules/analysis.py`, Codex1)

- Manager role required. Results are scoped by organization and key, idempotent by `request_id`, and an input
  conflict returns 409. Engine errors map to 422, and a missing solver returns 503.
- Requests are metered and admitted by the per-second rate limit; POST bodies are capped at 16 MiB.
- Residual risk: each Topology call holds one worker thread for up to 1 s of CPU inside a DB transaction. One
  organization at its per-second limit can occupy that many threads. Consider a per-organization concurrency cap
  or credit cost proportional to solver time before public exposure.
