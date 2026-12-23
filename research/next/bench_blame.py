"""SYNTHETIC. Accuracy and cost of locating the decisive step of a failed run with random replays."""

import random
from concurrent.futures import ProcessPoolExecutor
from statistics import mean

from common import engine, save

E = engine("blame")
RUNS = 300


def single(steps, replay):
    lo, hi, used = 1, steps, []
    while lo < hi:
        t = (lo + hi) // 2
        used.append(t)
        lo, hi = (t + 1, hi) if replay(t) else (lo, t)
    return lo, used


def majority(repeats):
    def method(steps, replay):
        lo, hi, used = 1, steps, []
        while lo < hi:
            t = (lo + hi) // 2
            used += [t] * repeats
            lo, hi = (
                (t + 1, hi) if 2 * sum(replay(t) for _ in range(repeats)) > repeats else (lo, t)
            )
        return lo, used

    return method


def bayes(high, low, delta=0.05, cap=2000):
    def method(steps, replay):
        seen, mass = [], [1 / steps] * steps
        while len(seen) < cap:
            top = max(range(steps), key=mass.__getitem__)
            if mass[top] >= 1 - delta:
                return top + 1, seen
            t = E.next_point(mass)
            ok = replay(t)
            seen.append(t)
            mass = [
                m * ((high if t < s else low) if ok else 1 - (high if t < s else low))
                for s, m in enumerate(mass, 1)
            ]
            total = sum(mass)
            mass = [m / total for m in mass]
        return None, seen

    return method


def crossing(delta=0.05, cap=2000):
    def method(steps, replay):
        search, used = E.Crossing(steps, delta), []
        while len(used) < cap and (t := search.state()["replay_from"]) is not None:
            search.add(t, replay(t))
            used.append(t)
        return search.state()["step"], used

    return method


def measure(rng, method, steps, high, low, repaired=False, varied=False):
    """`wrong`: not the last decisive step. `not_harmful`: the step named does not lower the success rate across 1/2."""
    right, wrong, harmless, replays, cost = 0, 0, 0, [], []
    for _ in range(RUNS):
        s = rng.randint(1, steps)
        # Counter-example: an earlier error, repaired two steps later by the agent itself.
        early = rng.randint(1, max(1, s - 3)) if repaired and s > 3 else None

        def is_bad(t, s=s, early=early):
            return t >= s or (early is not None and early <= t < early + 2)

        # varied: each point has its own rate, only the side is known
        rate = [
            (rng.uniform(0, low) if varied else low)
            if is_bad(t)
            else (rng.uniform(high, 1) if varied else high)
            for t in range(steps + 1)
        ]

        def replay(t, rate=rate):
            return rng.random() < rate[t]

        found, used = method(steps, replay)
        right += found == s
        wrong += found is not None and found != s
        harmless += found is not None and not (rate[found - 1] > 0.5 > rate[found])
        replays.append(len(used))
        cost.append(sum(steps - t for t in used))
    return {
        "correct": round(right / RUNS, 3),
        "wrong": round(wrong / RUNS, 3),
        "not_harmful": round(harmless / RUNS, 3),
        "mean_replays": round(mean(replays), 1),
        "mean_steps_regenerated": round(mean(cost), 1),
    }


def cell(item):
    """One experiment, with its own seed, so that they run in parallel and give the same figures."""
    group, name, method, steps, high, low, options = item
    methods = {"single": lambda: single, "majority": majority, "bayes": bayes, "crossing": crossing}
    kind, *args = method
    rng = random.Random(f"20261223:{group}:{name}")
    return group, name, measure(rng, methods[kind](*args), steps, high, low, **options)


def main():
    work = []
    for steps, high, low in ((32, 0.9, 0.1), (32, 0.7, 0.2), (128, 0.7, 0.2)):
        group = f"steps={steps},success_without_error={high},with_error={low}"
        for name, method in (
            ("bisection_one_replay", ("single",)),
            ("bisection_majority_of_9", ("majority", 9)),
            ("blame_95", ("bayes", high, low)),
            ("crossing_95", ("crossing",)),
        ):
            work.append((group, name, method, steps, high, low, {}))
    for name, declared, high, low, options in (
        ("rates_overstated_(0.9,0.1)_true_(0.7,0.2)", (0.9, 0.1), 0.7, 0.2, {}),
        ("rates_understated_(0.6,0.4)_true_(0.9,0.1)", (0.6, 0.4), 0.9, 0.1, {}),
        ("self_repaired_earlier_error", (0.9, 0.1), 0.9, 0.1, {"repaired": True}),
        ("rates_differ_at_every_step", (0.9, 0.1), 0.7, 0.3, {"varied": True}),
    ):
        work.append((name, "blame_95", ("bayes", *declared), 32, high, low, options))
        work.append((name, "crossing_95", ("crossing",), 32, high, low, options))
    out = {}
    with ProcessPoolExecutor(6) as pool:
        for group, name, result in pool.map(cell, work):
            out.setdefault(group, {})[name] = result
    good = {k: v for k, v in out.items() if k.startswith("steps=")}
    save(
        "blame",
        {
            "data": "synthetic",
            "well_specified": good,
            "misspecified": {k: v for k, v in out.items() if k not in good},
        },
    )


if __name__ == "__main__":
    main()
