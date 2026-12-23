# T57 · Costs, capacity and a feasible fallback

Each task i chooses exactly one agent a. Let c and t denote integer cost and duration, D the deadline
and m the number of distinct agents. Every valid assignment satisfies Σ t ≤ mD by unit capacity.
The [Lagrangian relaxation](https://math.mit.edu/~goemans/18433S15/TSP-CookCPS.pdf#page=10)
therefore gives a lower bound for each nonnegative integer p.

    cost ≥ ceil((Σ_i min_a (16 c_ia + p t_ia) − p m D) / 16)

The independent minima cannot exceed the sum for any fixed assignment. For a feasible assignment
the additional price term is nonpositive. Taking a ceiling is safe because cost is integral. This is
a familiar relaxation applied to declared task options. It drops individual capacities and precedence.
No empirical reliability is inferred.

The minimized sum is concave in price. At each price a minimizing assignment gives a supporting line
with slope equal to its total duration minus mD. Positive slope rules out better values to the left,
nonpositive slope rules out better values to the right. Binary search retains the best evaluated numerator
on the integer grid from 0 through 16 times the highest cost. All terms use integer arithmetic.
For feasible models a price at this ceiling already favors minimum duration on every task, breaking
ties by shortest duration. Any evaluated price remains valid even when a tighter relaxation exists.

The makespan lower bound is the larger of the longest precedence path using shortest durations and the
ceiling of minimum total work divided by m. Combine both bounds as cost·(D+1)+duration.
If a schedule exists, its objective is at least this large. No schedule is inferred from a bound alone.
When the lower bound alone violates budget or deadline the API omits the numerical certificate.
For solver solutions the larger of the analytic and floored solver bounds determines the reported gap.

## Candidate generation and fallback

Keep earliest finish and try seven price weights in decreasing longest-remaining-path order.
A parent's path is strictly longer than its child's since durations are positive. Each candidate appends
an assignment after all parents and the last use of that agent. Among choices ending by D it minimizes
16·cost + weight·end. Reject a partial run once it lacks a choice or exceeds budget.
Only complete schedules compete, by cost then finish. The best feasible witness caps the solver objective
and supplies its hint. A worse solution cannot replace it. A CP-SAT unknown with a witness stays
solver_status unknown and status feasible even with a zero gap. solution_source names the heuristic.
With no witness the status remains unknown. See the [solver status reference](https://developers.google.com/optimization/cp/cp_solver/).

## Reproduction and limits

Run uv run --offline --no-sync --with ortools==9.14.6206 python -m research.v2.bounds.
The [raw results](bounds.json) record one deterministic hint comparison and three one-second, one-worker
solver trials per synthetic graph. Tests in tests/independent/test_schedule_bounds.py compare lower bounds
and witness validity against exhaustive assignment and ordering on 160 seeded inputs. A separate three-task
example raises the minimum-cost sum from 0 to a valid bound of 6 using price 3.

| Tasks | Cost floor before / after | Earliest finish cost | Best hint cost | Returned cost | Relative gap | Median wall ms |
|---|---:|---:|---:|---:|---:|---:|
| 8 | 56 / 56 | 101 | 56 | 56 | 0 | 3 |
| 20 | 137 / 137 | 342 | 137 | 137 | 0 | 12 |
| 48 | 254 / 289 | 752 | 507 | 467 | 38.15% | 1014 |
| 96 | 393 / 760 | 1502 | 1334 | 1322 | 42.51% | 1036 |
| 128 | 495 / 911 | 1982 | 1690 | 1672 | 45.50% | 1045 |

For 96 tasks the earlier T39 hinted run returned 1488. At 48 tasks T39 sometimes achieved 434,
better than the current 467. These wall-limited trials vary across machines. The benchmark now uses the
engine's deterministic identifier order for earliest finish, unlike the earlier insertion-order baseline.
The first 8-task invocation includes solver import overhead. Time includes model building, not HTTP queueing.
Only the two smallest graphs reached certified optima. These observations cannot establish commercial gains.
