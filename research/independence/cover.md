# T56 · A checkable transversal for Independence

Only complete, unaffected evidence enters this calculation. Its registered origin sets must be nonempty.
Given a transversal H intersecting every eligible set, pick one member of H in each selected disjoint set.
Two selected sets cannot use the same member, proving the injection and hence |packing| ≤ |H|.
This is weak duality. No minimum transversal assumption or stochastic independence is needed.
The greedy rule is ordinary [set cover](https://courses.grainger.illinois.edu/cs498dl1/sp2015/notes/31-approx.pdf)
on the transposed incidence relation. Each label covers the proofs that use it.

The response carries hitting_set, cardinality_bound, selected and method. Rebuild the eligible sets from
the request, verify that each intersects hitting_set, and verify pairwise disjointness of selected.
The smaller of the two upper bounds is valid. Equality with the candidate count proves optimality.
The hitting set itself need not certify a tighter upper value returned by enumeration or mask_dp.
For two disjoint triangles, the optimum packing is two, the cardinality bound three and the minimum
transversal four. An exact computation is needed to close this gap. An empty eligible set returns no hits.

A heap stores each label's last known uncovered count. This can only decrease. If the current leader's
count is unchanged it wins, breaking ties by label. Otherwise update its key and repeat. Each decrease
charges at least one previously covered incidence for that label. At most E decreases occur for E incidences.
There are at most R labels and each mask has at most 512 bits. For n proofs, the resulting heap work
is O((R+E) log(R+1)) plus bit operations and output construction.

For n ≤ 16 we retain bounded exhaustive search. For larger inputs, if n·2^R ≤ limit and R ≤ 12,
the engine keeps the longest witness for each used mask. Identical sets cannot both be selected.
Processing each distinct set extends exactly the states disjoint from it. Future compatibility depends only
on the used mask, so discarding shorter witnesses preserves an optimum by induction.
The default limit is 65,536. Other inputs retain valid, possibly separated bounds.

## CP-SAT comparison

Run uv run --offline --no-sync --with ortools==9.14.6206 python -m research.independence.cover.
The [reference](cover.py) maximizes selected Boolean variables with at most one proof per recorded origin.
It requires [CP-SAT optimal status](https://developers.google.com/optimization/cp/cp_solver/).
The [raw results](cover.json) include construction and solving in one process, one worker, excluding imports.
Slack is the sum of upper minus optimum. Certification requires equal lower and upper.

| Family | Cases | Old slack | With H | With bounded exact search | Certified | Mean elapsed µs engine / CP |
|---|---:|---:|---:|---:|---:|---:|
| Supplied seed 20261215 | 500 | 2141 | 192 | 0 | 500 | 219 / 962 |
| Disjoint | 48 | 0 | 0 | 0 | 48 | 72 / 865 |
| Common hub | 48 | 936 | 0 | 0 | 48 | 58 / 1052 |
| Cycle | 48 | 0 | 0 | 0 | 48 | 84 / 1699 |
| Sparse | 48 | 476 | 31 | 31 | 4 | 119 / 1416 |

The cover alone reduced summed slack by 91.03% on the supplied 500 cases. This metric is specific to the
generator. All 692 reference optima fell inside the returned intervals. On sparse inputs 44 of 48 remain
uncertified. The solver remains useful there. Timings are local observations with no statistical speedup claim.
A separate API-sized graph with 512 proofs, 3,584 leaves and 16,384 links reached a known optimum of 112.
Fifteen full analyses used 453.125 ms process CPU in total. Windows clock resolution limits the individual timings.
No network, persistence, real-world independence, deployment performance or commercial value was measured.
