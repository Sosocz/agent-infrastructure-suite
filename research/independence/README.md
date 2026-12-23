# T44 · Recorded common causes

The input is a directed acyclic derivation graph inspired by [W3C PROV-DM](https://www.w3.org/TR/prov-dm/).
It is a restricted adjacency list. The caller maps terminal identifiers to canonical origin labels.
Aliases with the same label count once. Missing labels on undeclared leaves and empty derivations create unknown ancestry.
A failed label flags every downstream proof for review, even if another branch is unknown. A flag does not establish falsity.

## Invariant and bounds

In topological order assign each declared leaf one bit for its label. Each derived node takes the union of parent
masks and the logical OR of parent uncertainty. Induction gives exactly the recorded reachable labels, with
uncertainty whenever at least one branch is incomplete. Unknown evidence stays out of the packing while contributing
known overlaps. Cycles are rejected. Work for propagation is O((V+E) ceil(R/w)) word operations for R labels and
word width w, excluding sorting and output. Limits are 4096 declared nodes, 16384 parent links, 512 proofs and
16384 expanded proof-to-label incidences.

Among complete unaffected proofs, maximize the number with pairwise disjoint root sets. This is set packing.
A greedy witness ordered by set size and identifier certifies a lower bound. If each eligible set contains at
least m labels and their union has size r, any k disjoint sets require km ≤ r. The upper bound is therefore
min(number eligible, floor(r/m)), or zero for empty input. For up to 16 proofs the default limit of 65536
candidate checks covers every subset. A size is eliminated only after testing every combination at that size.
Above that threshold small label sets may also admit exact mask DP. Equal bounds certify optimality.
See the [T56 comparison](cover.md) for the returned transversal, work limits and CP-SAT measurements.

## Counterexamples and reproduction

* Sets {A}, {A,B}, {B} form one connected component yet two disjoint proofs exist.
* First taking {X,Y} blocks both {X,U} and {Y,V}. Greedy returns one while the optimum is two.
* Two distinct recorded roots can be copies of one omitted source. Disjointness alone cannot justify multiplying probabilities.

Run uv run --no-sync python -m pytest tests/independent/test_independence.py tests/independent/test_v2_math.py.
The DAG oracle compares recursive root sets and exhaustive pairwise compatibility on 500 seeded graphs.
The earlier set packing comparison covers 1500 instances. See also the separate
[mask-based review](../validation/codex1_v6.py). No distributional independence is certified.
