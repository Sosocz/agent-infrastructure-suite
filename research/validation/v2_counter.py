"""Independent counter-expertise of the V2 dossier (R4, R5, launch review) — claude, 15/12, task T29.

Written without reading or importing research/v2/reference/*.py or the engines. Every number below is
recomputed from first principles with exact rationals, then compared with the figure printed in the
reference reports (R4-MCP.md, R5-future-agents.md, revue-lancement.md).

Run: python -m research.validation.v2_counter          (writes v2_counter.json next to this file)
"""

import itertools
import json
import random
import sys
from fractions import Fraction as F
from math import comb, prod
from pathlib import Path

from research.validation.oracle_r15_engine import oracle as r15_oracle

ALPHA = F(1, 20)


# ---------------------------------------------------------------- R-MCP-1: stratified one-look audit
def miss(N, n, d):
    """P(no defect among n draws without replacement | d defects among N)."""
    return F(comb(N - d, n), comb(N, n)) if n <= N - d else F(0)


def worst_exhaustive(groups, D):
    """max over every allocation d_i >= 0, d_i <= N_i, sum d_i = D, of prod miss(N_i, n_i, d_i)."""
    best = None
    sizes = [N for N, _ in groups]

    def rec(i, left, acc):
        nonlocal best
        if i == len(groups) - 1:
            if left <= sizes[i]:
                v = acc * miss(*groups[i], left)
                best = v if best is None or v > best else best
            return
        for d in range(min(left, sizes[i]) + 1):
            rec(i + 1, left - d, acc * miss(*groups[i], d))

    rec(0, D, F(1))
    return best if best is not None else F(0)


def worst_greedy(groups, D):
    """Claimed algorithm: product of the D largest ratios taken in prefix order (sorted merge)."""
    ratios = []
    for N, n in groups:
        for d in range(N):  # ratio to go from d to d+1 defects in this group
            ratios.append(F(N - n - d, N - d) if N - n - d > 0 else F(0))
    if D > sum(N for N, _ in groups):
        return F(0)
    ratios.sort(
        reverse=True
    )  # each group's list is non-increasing, so a global sort respects prefixes
    return prod(ratios[:D], start=F(1))


def check_greedy(cases=3000, seed=15122026):
    rng = random.Random(seed)
    bad = []
    for _ in range(cases):
        k = rng.randint(1, 4)
        groups = []
        for _ in range(k):
            N = rng.randint(1, 8)
            groups.append((N, rng.randint(0, N)))
        D = rng.randint(1, sum(N for N, _ in groups))
        if worst_exhaustive(groups, D) != worst_greedy(groups, D):
            bad.append((groups, D))
    # monotonicity of the ratio lists (the premise of the greedy argument)
    nonmono = 0
    for N in range(1, 30):
        for n in range(N + 1):
            r = [F(N - n - d, N - d) if N - n - d > 0 else F(0) for d in range(N)]
            nonmono += any(r[i] < r[i + 1] for i in range(N - 1))
    return {
        "cases": cases,
        "disagreements": len(bad),
        "first": bad[:3],
        "ratio_non_monotone_lists": nonmono,
    }


def single_group(N=10000, D=100):
    n = 0
    lo, hi = 0, N
    while lo < hi:  # smallest n with miss <= alpha (miss is non-increasing in n)
        mid = (lo + hi) // 2
        if miss(N, mid, D) <= ALPHA:
            hi = mid
        else:
            lo = mid + 1
    n = lo
    return {
        "N": N,
        "D": D,
        "n_min": n,
        "risk_n": float(miss(N, n, D)),
        "risk_n_minus_1": float(miss(N, n - 1, D)),
    }


def two_groups(N1=900, N2=100, c1=F(1, 10), c2=F(2), D=10):
    best = None
    feasible = 0
    for n2 in range(N2 + 1):
        # smallest n1 for this n2 (worst risk non-increasing in n1)
        lo, hi = 0, N1 + 1
        while lo < hi:
            mid = (lo + hi) // 2
            if worst_exhaustive([(N1, mid), (N2, n2)], D) <= ALPHA:
                hi = mid
            else:
                lo = mid + 1
        if lo > N1:
            continue
        feasible += 1
        cost = c1 * lo + c2 * n2
        if best is None or cost < best[0]:
            best = (cost, lo, n2)
    cost, n1, n2 = best
    risk = worst_exhaustive([(N1, n1), (N2, n2)], D)
    # all checks in the cheap group: the D defects can hide in the expensive one
    cheap_only = worst_exhaustive([(N1, N1), (N2, 0)], D)
    # the figure quoted for the "proportional" reference
    quoted = (232, 26)
    q_risk = worst_exhaustive([(N1, quoted[0]), (N2, quoted[1])], D)
    # strict proportional (n1 = 9 * n2), cheapest feasible
    prop = None
    for n2p in range(N2 + 1):
        if worst_exhaustive([(N1, 9 * n2p), (N2, n2p)], D) <= ALPHA:
            prop = (9 * n2p, n2p, float(c1 * 9 * n2p + c2 * n2p))
            break
    # n1 = round(0.9 n), n2 = n - n1, smallest total n
    prop_round = None
    for n in range(1, N1 + N2 + 1):
        a = round(F(9, 10) * n)
        b = n - a
        if b <= N2 and a <= N1 and worst_exhaustive([(N1, a), (N2, b)], D) <= ALPHA:
            prop_round = (a, b, float(c1 * a + c2 * b))
            break
    return {
        "optimum": {"n1": n1, "n2": n2, "cost_eur": float(cost), "worst_risk": float(risk)},
        "feasible_n2_values": feasible,
        "cheap_only_worst_risk": float(cheap_only),
        "quoted_232_26": {"cost_eur": float(c1 * 232 + c2 * 26), "worst_risk": float(q_risk)},
        "strict_9_to_1": prop,
        "rounded_proportional_smallest_total": prop_round,
    }


# ---------------------------------------------------------------- R-MCP-2: certificate scope
def subset_scope(Nmax=8):
    """For every N <= Nmax, D, subset size s: max defects in the subset compatible with <= D-1 overall."""
    bad = 0
    count = 0
    for N in range(1, Nmax + 1):
        for bound in range(N + 1):  # claim: at most `bound` defects overall
            for s in range(N + 1):
                worst = max(
                    sum(defects[:s])
                    for m in range(bound + 1)
                    for defects in [
                        [1] * m + [0] * (N - m)
                    ]  # placing defects first maximises the subset
                )
                count += 1
                bad += worst != min(bound, s)
    return {"configurations": count, "mismatches": bad}


# ---------------------------------------------------------------- R-MCP-3: fencing (my own model)
def fencing_model(max_steps=7):
    """Two agents, one task. Ops: claim (bumps epoch, needs no valid lease or lease expired), expire,
    publish(agent) with the epoch the agent holds. Invariant: at most one accepted result and the
    accepted publisher held the current epoch and a live lease at publish time."""
    ops = ["claim0", "claim1", "expire", "pub0", "pub1"]
    violations = 0
    late_rejected = 0
    explored = 0
    for length in range(1, max_steps + 1):
        for seq in itertools.product(ops, repeat=length):
            epoch, owner, live, held, accepted = 0, None, False, [None, None], []
            for op in seq:
                explored += 1
                if op.startswith("claim"):
                    a = int(op[-1])
                    if not live and not accepted:
                        epoch += 1
                        owner, live, held[a] = a, True, epoch
                elif op == "expire":
                    live = False
                else:
                    a = int(op[-1])
                    ok = (not accepted) and live and owner == a and held[a] == epoch
                    if ok:
                        accepted.append((a, held[a], epoch))
                    elif held[a] is not None and held[a] != epoch:
                        late_rejected += 1
            if len(accepted) > 1 or any(h != e for _, h, e in accepted):
                violations += 1
    return {
        "op_steps_explored": explored,
        "violations": violations,
        "stale_publications_rejected": late_rejected,
        "note": "own abstract model; counts are not comparable with R4's 5125 transitions (different model)",
    }


# ---------------------------------------------------------------- R5-B: disjoint evidence (set packing)
def mis_size(sets):
    """Max number of pairwise-disjoint sets, by branch on the first set (independent of any DP)."""
    if not sets:
        return 0
    first, rest = sets[0], sets[1:]
    take = 1 + mis_size([s for s in rest if not (s & first)])
    skip = mis_size(rest)
    return max(take, skip)


def brute_packing(sets):
    best = 0
    for r in range(len(sets), 0, -1):
        for combo in itertools.combinations(sets, r):
            if all(not (a & b) for a, b in itertools.combinations(combo, 2)):
                return r
    return best


def components(sets):
    parent = list(range(len(sets)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, j in itertools.combinations(range(len(sets)), 2):
        if sets[i] & sets[j]:
            parent[find(i)] = find(j)
    return len({find(i) for i in range(len(sets))})


def packing(cases=1500, seed=5):
    rng = random.Random(seed)
    bad = 0
    comp_under = 0
    for _ in range(cases):
        n = rng.randint(1, 9)
        origins = rng.randint(1, 6)
        sets = [frozenset(rng.sample(range(origins), rng.randint(1, origins))) for _ in range(n)]
        a, b = mis_size(sets), brute_packing(sets)
        bad += a != b
        comp_under += components(sets) < a
    ex = [frozenset("A"), frozenset("AB"), frozenset("B")]
    return {
        "cases": cases,
        "disagreements": bad,
        "components_underestimate_cases": comp_under,
        "example_A_AB_B": {"max_disjoint": mis_size(ex), "components": components(ex)},
    }


# ---------------------------------------------------------------- R5-C: Fréchet bounds
def frechet(steps=100, p=F(99, 100)):
    q = 1 - p
    lower = max(F(0), 1 - steps * q)
    upper = p
    # attainability on a finite probability space of 100 equally likely atoms
    atoms = 100
    disjoint = [{i} for i in range(steps)]  # failure i on atom i, each prob 1/100
    nested = [{0} for _ in range(steps)]  # all failures on atom 0
    p_all_disjoint = F(atoms - len(set().union(*disjoint)), atoms)
    p_all_nested = F(atoms - len(set().union(*nested)), atoms)
    return {
        "independent": float(p**steps),
        "lower": str(lower),
        "upper": str(upper),
        "attained_lower": str(p_all_disjoint),
        "attained_upper": str(p_all_nested),
    }


# ---------------------------------------------------------------- launch review §B: repeated audits
def ppr_false_cert(N=100, tol=9, true_m=10, a=1, b=1, alpha=ALPHA):
    """Exact P(certified) when the claim is false, by a hypergeometric path DP on (t, k) with my oracle."""
    mass = {0: F(1)}
    cert = F(0)
    for t in range(N + 1):
        nxt = {}
        for k, p in mass.items():
            st = r15_oracle(N, tol, alpha, t, k, a, b)
            if st == "certified":
                cert += p
            elif st == "continue" and t < N:
                rem = N - t
                if true_m - k:
                    nxt[k + 1] = nxt.get(k + 1, F(0)) + p * F(true_m - k, rem)
                if rem - (true_m - k):
                    nxt[k] = nxt.get(k, F(0)) + p * F(rem - (true_m - k), rem)
        mass = nxt
        if not mass:
            break
    return cert


def repeated():
    out = {}
    quoted = {(1, 1): F(12739588907, 4327577364110), (1, 9): F(13464705607, 618225337730)}
    for (a, b), q in quoted.items():
        p = ppr_false_cert(a=a, b=b)
        out[f"prior_{a}_{b}"] = {
            "per_audit": float(p),
            "matches_quoted_fraction": p == q,
            "at_least_one_in_20": float(1 - (1 - p) ** 20),
        }
    return out


def main():
    res = {
        "r_mcp_1_greedy_vs_exhaustive": check_greedy(),
        "r_mcp_1_single_group": single_group(),
        "r_mcp_1_two_groups": two_groups(),
        "r_mcp_2_subset_scope": subset_scope(),
        "r_mcp_3_fencing": fencing_model(),
        "r5_b_packing": packing(),
        "r5_c_frechet": frechet(),
        "review_b_repeated_audits": repeated(),
    }
    out = Path(__file__).with_name("v2_counter.json")
    out.write_text(json.dumps(res, indent=2, default=str) + "\n", encoding="utf-8")
    print(json.dumps(res, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
