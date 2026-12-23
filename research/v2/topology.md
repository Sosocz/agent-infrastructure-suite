# T39 · Scheduling with declared alternatives

Historical experiment before T57. See [current bounds and fallback semantics](bounds.md) and
[distribution profiles](../../docs/analysis-capabilities.md). The old timing tables and null fallback
gap below apply to T39 only. The current benchmark runner uses the updated engine.

The model follows [OR-Tools job shop scheduling](https://developers.google.com/optimization/scheduling/job_shop).
It uses [CP-SAT](https://developers.google.com/optimization/cp/cp_solver) with one optional interval per permitted assignment,
exactly one assignment per task, no overlap within an agent and end-before-start precedence.
All time and cost units are integers. The caller supplies estimates. No completion probabilities are inferred.

## What can be proved

Let D be the deadline, C the assignment cost and M the latest end. Minimize (D+1)C + M.
Since 1 ≤ M ≤ D, reducing C by one beats any possible increase in M. Equal costs favor the earliest finish.
Under the input limits the objective is at most 10^9(10^6+1)+10^6, below 2^53.
For feasible CP solutions the relative gap is (objective − floored lower bound)/objective.
It describes the combined objective. Only an optimal solver status certifies the optimum of this model.

A feasible schedule induces a topological ordering by start time because every duration is positive.
Fix this order and the assignments. Starting each task at the maximum of its parents' finishes and the previous
finish on its agent never delays it, by induction. This justifies the small exhaustive oracle over permutations
and assignments in tests/independent/test_topology.py. It matched 60 seeded cases, including infeasibility.

The production hint uses the same append rule with a deterministic topological order and earliest finishing agent.
Every prefix respects capacity and precedence by construction. The final budget and deadline are checked before
using the witness. A failed heuristic says nothing about infeasibility. If CP reports unknown, a valid witness
can still yield status feasible, solution_source earliest_finish, solver_status unknown and null bound and gap.
Without a witness, unknown remains unknown. Missing OR-Tools yields an API error. No agent is launched.

## Local comparison

Three runs per fixed synthetic instance, one worker, seed 39 and one second of solver time.
Pairs are cost / finish. Times are median wall time including model construction for the hinted variant.

| Tasks / agents | Best single | Greedy | CP unhinted | CP hinted | Hinted gap | ms |
|---|---|---|---|---|---|---|
| 8 / 2 | 105 / 41 | 101 / 21 | 56 / 22 | 56 / 22 | 0 | 9.4 |
| 20 / 4 | infeasible | 330 / 20 | 137 / 46 | 137 / 46 | 0 | 91.5 |
| 48 / 6 | infeasible | 786 / 22 | 414 / 38 | 434–467 / 38 | 41.51–45.64% | 1017.8 |
| 96 / 8 | infeasible | 1497 / 32 | unknown | 1488 / 31 | 73.58% | 1035.7 |

The hint produced a feasible solution in all three 96-task trials. It worsened cost at 48 tasks.
These repeated runs measure timing variability on four inputs only. They cannot establish average superiority.
The simple greedy baseline follows insertion order among ready tasks. The engine sorts identifiers for stable hints.
The raw files preserve the [initial run](topology-results.json) and [paired comparison](topology-hinted.json).
Wall limits can change results even with the same seed. No network, queueing, retries or quality model is included.

Run from repository root with uv run --no-sync --with ortools==9.14.6206 python -m research.v2.topology_bench.
Use the same environment for python -m pytest tests/independent/test_topology.py.
The optional [9.14.6206 distribution](https://pypi.org/project/ortools/9.14.6206/) has an
[Apache 2.0 upstream license](https://github.com/google/or-tools/blob/v9.14/LICENSE).
This local evaluation leaves the production lock unchanged. Transitive redistribution review remains outstanding.
