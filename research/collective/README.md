# T46 · What a quorum and a context budget can establish

The [reproduction](check.py) uses the existing Transfer planner and Python's standard library.
Run python -m research.collective.check from repository root and compare with [results.json](results.json).
Run python -m pytest tests/independent/test_collective.py for the independent checks.
These are applications of known results. No new consensus algorithm is claimed.

## Conflicting successors

Fix a membership of n distinct authenticated identities, a namespace, a revision and a previous state hash.
A certificate needs q distinct signatures bound to that tuple and its proposed successor. At most f identities
can sign both alternatives. Others durably sign at most one, even across restarts. A central Sync lease alone
does not imply these assumptions.

Any two q-subsets intersect in at least max(0, 2q − n) identities by inclusion-exclusion. Thus 2q > n + f
forces a common honest signer and rules out two conflicting certificates. Conversely choose disjoint subsets
when 2q ≤ n. Otherwise choose two sets whose union contains everyone, giving intersection 2q − n.
If this intersection has size at most f, let only the intersection double-sign. Both certificates can exist.
For n=6, q=4, f=2, groups 1234 and 3456 share only 3 and 4. For n=7, q=5, f=2, at least three must overlap.

Even if all honest identities agree and are reachable, f silent signers require q ≤ n − f to collect enough votes.
Combining the inequalities gives n ≥ 3f+1, with q=n−f sufficient for both tests. This is a fixed-threshold
intersection argument. It provides no termination, view change, network delivery, or truth guarantee.
It differs from the communication models in [Lamport, Shostak and Pease](https://lamport.azurewebsites.net/pubs/byz.pdf).
For replicated execution consult [Castro and Liskov](https://www.usenix.org/conference/osdi-99/practical-byzantine-fault-tolerance).
The exhaustive check covered 240 parameter triples and 17,568 ordered pairs of nonempty equal-sized sets for n ≤ 8.

## Same variance, different majority error

For n equal-variance votes with positive common variance v and average pairwise correlation r,
expanding the variance of their mean gives v(1+(n−1)r)/n. When the denominator is positive,
n/(1+(n−1)r) matches variance to an independent sample. It cannot determine the majority tail.

Consider three binary error indicators with marginal error 10% and independent pairs.
Each pair fails together with probability 0.01. Let t be the probability of three failures.
For any specified pair, its exact two-error pattern has probability 0.01−t.
For any single specified error alone the probability is 0.08+t. No errors has probability 0.73−t.
All masses are nonnegative for 0 ≤ t ≤ 0.01 and sum to one. Hence majority error is
3(0.01−t)+t = 0.03−2t. Both extremes, 1% and 3%, are attained despite identical pairwise observations.
Full independence would give 2.8%. The test reconstructs every pair table with exact fractions at both endpoints.
Agent Trust should keep mandatory checks explicit. A count of disjoint recorded sources cannot justify a vote reliability.

## Context selection

Assume a version-checked authorized DAG, a predecessor-closed set of completed tasks, mandatory parent outputs,
no recomputation of completed tasks and a requirement to execute all pending tasks. A completed result is necessary
if it directly feeds a pending task. Removing it prevents that consumer from running. Keeping all such results is
sufficient by executing the remaining tasks in topological order. This uniquely minimal set is already returned
as required_results by [Transfer](../../backend/engines/transfers.py). Transitive ancestors behind an available
intermediate may still be necessary for provenance. Keep those references separately.

A seed-460 generator drew 500 nine-task DAGs with independent forward edge probability 0.25 and completed
prefix length uniform from one through seven. An oracle simulated every retained subset, 17,390 in total.
All 500 frontiers were minimal. They retained 1,259 of 1,966 completed outputs. A last-k policy with exactly the
same per-instance count sufficed on 251 graphs. These are counts of items, not bytes or measured token savings.
With recomputation, alternative tools, optional parents, or changed authorization the optimization problem changes.

A separate information-theoretic counterexample uses independent fair bits X and Y and target Z=X XOR Y.
Each input alone leaves Z uniform. Together they determine Z. Mutual information is 0, 0 and 1 bit respectively.
The marginal gain from Y increases when X is retained, contradicting diminishing returns. This rules out a
generic greedy guarantee based solely on individual information. See [Quax et al. on information synergy](https://pure.uva.nl/ws/files/19401738/entropy_19_00085.pdf).
