"""Section B of s3/PROTOCOLE.md, on recorded real agent runs. python bench_referee.py"""

import math
import random
from statistics import mean

from common import engine, outcomes, save

DEV, SEED, ALPHA = 51001, 730017, 0.05
e = engine("referee")


def suites():
    groups = {}
    for name, run in outcomes().items():
        model, domain, setup = name.rsplit("_", 2)
        runs = "".join(run["truth"])
        if set(runs) <= {"0", "1"}:
            groups.setdefault((domain, "default" if setup == "base" else setup), {})[model] = [
                int(x) for x in runs
            ]
    return groups


def wald(new, old_rate, gap=0.1):
    """Sequential probability ratio tests against old rate +- gap, runs treated as independent draws."""
    up = down = 0.0
    top = math.log((1 - ALPHA) / ALPHA)
    clip = lambda p: min(0.99, max(0.01, p))
    p0, hi, lo = clip(old_rate), clip(old_rate + gap), clip(old_rate - gap)
    for t, x in enumerate(new, 1):
        up += math.log(hi / p0) if x else math.log((1 - hi) / (1 - p0))
        down += math.log(lo / p0) if x else math.log((1 - lo) / (1 - p0))
        if max(up, down) >= top:
            return ("above" if up > down else "below"), t
        if max(up, down) <= -top:
            return "no_change", t
    return "open", len(new)


def naive(new, old):
    """A 5% paired z-test looked at after every run from the tenth on."""
    total = squares = 0
    for t, (x, y) in enumerate(zip(new, old), 1):
        total += x - y
        squares += (x - y) ** 2
        spread = squares / t - (total / t) ** 2
        if t >= 10 and spread > 0 and abs(total) / math.sqrt(t * spread) >= 1.96:
            return ("above" if total > 0 else "below"), t
    return "open", len(new)


def certain(new, old):
    goal, won, n = sum(old), 0, len(new)
    for t, x in enumerate(new, 1):
        won += x
        if won > goal or won + n - t < goal:
            return ("above" if won > goal else "below"), t
    return "at_the_target", n


def one(new, old, rng):
    order = rng.sample(range(len(new)), len(new))
    x, y = [new[i] for i in order], [old[i] for i in order]
    got = e.compare(x, len(x), ALPHA, old=y)
    return {
        "referee": (got["verdict"], got["used"]),
        "certain_only": certain(x, y),
        "wald_gap_10": wald(x, mean(old)),
        "z_test_looked_at_each_run": naive(x, y),
    }


def summary(rows):
    out = {}
    for method in rows[0][2]:
        said = [(truth, n, got[method]) for truth, n, got in rows]
        out[method] = {
            "runs_saved": round(mean(1 - used / n for _, n, (_, used) in said), 4),
            "wrong_verdict": round(
                mean(v in ("above", "below") and v != t for t, _, (v, _) in said), 4
            ),
            "decided": round(
                mean(v in ("above", "below", "at_the_target") for _, _, (v, _) in said), 4
            ),
        }
    return out


def level(new, old, rng):
    """Same suite, changed at random places until both versions have exactly the same total."""
    new = list(new)
    while (gap := sum(new) - sum(old)) != 0:
        new[rng.choice([i for i, x in enumerate(new) if x == (gap > 0)])] = int(gap < 0)
    return new


def pairs(rng, orders):
    real, edge, by_gap = [], [], {}
    for models in suites().values():
        for a, new in models.items():
            for b, old in models.items():
                if a == b or len(new) != len(old):
                    continue
                truth = (
                    "above"
                    if sum(new) > sum(old)
                    else "below"
                    if sum(new) < sum(old)
                    else "at_the_target"
                )
                rows = [(truth, len(new), one(new, old, rng)) for _ in range(orders)]
                real += rows
                gap = abs(sum(new) - sum(old)) / len(new)
                by_gap.setdefault(
                    "under_5_points"
                    if gap < 0.05
                    else "5_to_15_points"
                    if gap < 0.15
                    else "over_15_points",
                    [],
                ).extend(rows)
                flat = level(new, old, rng)
                edge += [("at_the_target", len(new), one(flat, old, rng)) for _ in range(orders)]
    return {
        "real_pairs": summary(real),
        "no_true_difference": summary(edge),
        "by_gap": {k: summary(v) for k, v in by_gap.items()},
    }


def with_history(rng, orders):
    """The other recorded agents, new version excluded, give the score expected for each task."""
    rows, noise = [], []
    for models in suites().values():
        for a, new in models.items():
            others = [v for m, v in models.items() if m != a and len(v) == len(new)]
            for old in others:
                if len(others) < 2:
                    continue
                truth = (
                    "above"
                    if sum(new) > sum(old)
                    else "below"
                    if sum(new) < sum(old)
                    else "at_the_target"
                )
                n, flat = len(new), level(new, old, rng)
                past = [mean(v[i] for v in others) for i in range(n)]
                blind = rng.sample(past, n)
                for _ in range(orders):
                    order = rng.sample(range(n), n)
                    cut = lambda v, order=order: [v[i] for i in order]
                    got = {
                        "without_history": e.compare(cut(new), n, ALPHA, old=cut(old)),
                        "with_history": e.compare(
                            cut(new), n, ALPHA, old=cut(old), history=cut(past)
                        ),
                        "with_shuffled_history": e.compare(
                            cut(new), n, ALPHA, old=cut(old), history=cut(blind)
                        ),
                    }
                    rows.append((truth, n, {k: (g["verdict"], g["used"]) for k, g in got.items()}))
                    edge = e.compare(cut(flat), n, ALPHA, old=cut(old), history=cut(past))
                    noise.append(edge["verdict"] != "at_the_target")
    return summary(rows) | {"wrong_with_history_when_equal": round(mean(noise), 4)}


def halving(table, order, budget):
    alive, spent, done, rounds = sorted(table), 0, 0, math.ceil(math.log2(len(table)))
    for _ in range(rounds):
        more = min(int(budget / rounds / len(alive)), len(order) - done)
        done += more
        spent += more * len(alive)
        alive.sort(key=lambda c: -sum(table[c][i] for i in order[:done]))
        alive = alive[: math.ceil(len(alive) / 2)]
    return alive[0], spent


def selection(rng, draws):
    out = {}
    pools = {}
    for name, run in outcomes().items():
        model, domain, setup = name.rsplit("_", 2)
        runs = "".join(run["truth"])
        if set(runs) <= {"0", "1"} and domain.startswith("telecom"):
            pools.setdefault("telecom_setups_" + model.split("-2025")[0], {})[
                f"{domain}_{setup}"
            ] = [int(x) for x in runs]
    for pool, table in pools.items():
        if len(table) < 3 or len({len(v) for v in table.values()}) != 1:
            continue
        n, best = len(next(iter(table.values()))), max(sum(v) for v in table.values())
        top = {c for c, v in table.items() if sum(v) == best}
        rows = []
        for _ in range(draws):
            order = rng.sample(range(n), n)
            got = e.select({c: [v[i] for i in order] for c, v in table.items()}, n, ALPHA)
            pick = max(
                got["in_the_race"], key=lambda c: sum(table[c][i] for i in order[: got["runs"]])
            )
            other, spent = halving(table, order, got["runs"])
            rows.append(
                (
                    bool(top & set(got["in_the_race"])),
                    1 - got["runs"] / (n * len(table)),
                    len(got["in_the_race"]),
                    pick in top,
                    other in top,
                    1 - spent / (n * len(table)),
                    best / n - sum(table[other]) / n,
                )
            )
        out[pool] = {
            "configurations": len(table), "suite": n, "rates": {c: round(sum(v) / n, 3) for c, v in table.items()},
            "best_kept": mean(r[0] for r in rows), "runs_saved": round(mean(r[1] for r in rows), 4),
            "left_at_the_end": round(mean(r[2] for r in rows), 2),
            "halving_same_budget": {"best_chosen": mean(r[4] for r in rows), "runs_saved": round(mean(r[5] for r in rows), 4), "points_lost": round(mean(r[6] for r in rows), 4)},
        }  # fmt: skip
    return out


if __name__ == "__main__":
    import json
    import sys

    dev = "dev" in sys.argv
    if "history" in sys.argv:
        result = {"data": "real", "alpha": ALPHA} | with_history(
            random.Random(DEV if dev else SEED), 8 if dev else 60
        )
        if dev:
            print(json.dumps(result, indent=1))
        else:
            save("s3_referee_history", result)
        raise SystemExit
    rng = random.Random(DEV if dev else SEED)
    result = {"data": "real", "alpha": ALPHA} | pairs(rng, 8 if dev else 60)
    result["selection"] = selection(rng, 10 if dev else 60)
    if dev:
        print(json.dumps(result, indent=1))
    else:
        save("s3_referee", result)
