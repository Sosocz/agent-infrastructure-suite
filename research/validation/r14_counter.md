# R14 counter-expertise (T41)

Independent check of [research/benchmarks/r14.md](../benchmarks/r14.md) (Codex2, T21). The script
[r14_counter.py](r14_counter.py) imports nothing from `research/benchmarks/r14.py`; raw output in
[r14_counter.json](r14_counter.json). Run: `uv run python -m research.validation.r14_counter`
(about 10 s).

| Claim | Method here | Result |
|---|---|---|
| Q = ∫ q^k (1−q)^(n−k) dq = 1 / ((n+1) C(n,k)) | exact Beta function k!(n−k)!/(n+1)! as fractions, all 0 ≤ k ≤ n < 40 | 820 cases, 0 mismatches |
| Mixture widths, 13 cells of r14.json | boundaries of {p : log Q − log L(p) < log 20} by bisection with 60-digit decimals | largest difference 4.9 × 10⁻⁶, all within the 5-decimal rounding of the table |
| Mixture narrower than the three baselines in the 12 original cells; ranking reversed at 500,000 / 1,000,000 | recorded baselines compared with the recomputed widths | confirmed: 12/12 narrower, Howard stitched narrower at 10⁶ |
| First exit by attempt 256: 1.6201 % (p = 0.01), 1.8440 % (0.05), 3.1853 % (0.5) | own exact rational dynamic programme (survivor masses as fractions, exit counted once) | identical to the recorded exact fractions |
| Same, a check of another nature | Monte Carlo, 20,000 paths per rate | 1.55 %, 1.78 %, 3.41 %, each within 3.3 standard deviations of the exact value |
| Ville: probability of ever leaving ≤ 1/20 | exact cumulative exit probability at every n ≤ 256 | below 5 % at every horizon for the three rates |

The argument in r14.md is the standard one (nonnegative martingale Q/L(p) of mean one, Ville's
inequality; Howard et al. 2021) and holds as written for independent Bernoulli attempts with a
fixed p, observed in order, with the mixing distribution fixed in advance.

Caveats confirmed rather than found:

- The guarantee does not cover a failure-only log, a cohort whose p changes, or a stream where the
  team adapts the model to results (stated in r14.md).
- Choosing, after observation, the narrowest of the four methods would need its own simultaneous
  guarantee; the 10⁶ reversal shows the choice matters.
- The exact 3.19 % at p = 0.5 is a finite-horizon figure, not the asymptotic probability of ever
  leaving, which is bounded by 5 % only.

Verdict: R14 validated as stated. The deployed endpoint keeping its Hoeffding bound is consistent
with r14.md: a production change would need bounded-cost computation and outward rounding.
