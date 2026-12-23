# T58 · Majority reliability under uncertain dependence

A quorum can prevent conflicting commitments under the [T46 assumptions](README.md). Reliability of
its decision is a separate question. Assume n binary error indicators with common marginal p and common
pairwise **joint** error probability b. The question is how often at least k errors can occur. These are
hypotheses about the joint distribution. The Independence API cannot estimate p or b from source labels.

## Known method and checkable extremizers

Use a finite moment problem. See [Ramachandra and Natarajan on tight bounds with pairwise independence](https://arxiv.org/abs/2006.00516).
For K equal to the number of errors, E[K] = np and E[K²] = np + n(n−1)b by expansion.
Every admissible law induces a distribution on 0 through n with these moments.
Conversely draw K with any such distribution and choose a uniform subset of K agents to err.
Each indicator then has expectation E[K]/n and each pair E[K(K−1)]/(n(n−1)).
This preserves the tail exactly, so both count extrema are sharp. Exchangeability is sufficient for
attainment. The original population need not be exchangeable.

The feasible probabilities form a compact polytope with three equality rows. A support of size greater
than three admits a nonzero null vector on those columns. Perturbing either way by a sufficiently small
amount preserves feasibility, ruling out an extreme point. A linear optimum occurs at a vertex. For
three distinct counts i,j,l the probability at i is

    (E[K²] − (j+l)E[K] + jl) / ((i−j)(i−l)).

Take expectations of (K−j)(K−l) to see this. Zero mass allows smaller supports. Enumerate triples,
reject negative weights, retain minimal and maximal tails with rational witnesses. No feasible triple
means inconsistent assumptions. The reference caps n at 24. It does not replace a general LP solver.

## Reproduction

Run python -m research.collective.dependence. For the independent test use
uv run --locked --extra topology python -m pytest tests/independent/test_dependence.py.
OR-Tools GLOP separately optimizes over every binary configuration and constrains individual and
pair marginals. Forty min/max comparisons (n=3…7, two marginal levels, two pair laws) matched within
1e−8. The tests also check the witness moments exactly.

For strict majority with p=0.1, the bounds below apply to separate hypothetical populations.

| n | Fully independent | Pairwise independent, b=0.01 | Pairwise correlation 0.5, b=0.055 |
|---|---:|---:|---:|
| 3 | 2.8% | 1–3% | 5.5–14.5% |
| 5 | 0.856% | 0–3.333…% | 4–16% |
| 9 | 0.089092% | 0–3.6% | 2.8–17.2% |
| 15 | 0.00336249% | 0–2.61905% | 2.125–17.875% |

For nine pairwise-independent indicators an attaining law puts probabilities 61/250, 18/25 and 9/250
on 0, 1 and 5 errors. All pairs have zero [mutual information](https://web.stanford.edu/class/stats311/lecture-notes.pdf)
because the two-by-two tables factor. The full vector cannot be independent because it never has two errors.
Thus a pairwise information screen cannot justify the independent majority estimate. Do not select a larger
agent team solely by that estimate. Compare topology cost at a fixed, externally justified risk ceiling.
These numbers do not estimate operational failure rates or account for uncertainty in measured inputs.
