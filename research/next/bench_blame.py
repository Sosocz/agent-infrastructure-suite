"""SYNTHETIC. Accuracy and cost of locating the decisive step of a failed run with random replays."""

import random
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


def measure(rng, method, steps, high, low, repaired=False):
    right, wrong, replays, cost = 0, 0, [], []
    for _ in range(RUNS):
        s = rng.randint(1, steps)
        # Counter-example: an earlier error, repaired two steps later by the agent itself.
        early = rng.randint(1, max(1, s - 3)) if repaired and s > 3 else None

        def replay(t, s=s, early=early):
            bad = t >= s or (early is not None and early <= t < early + 2)
            return rng.random() < (low if bad else high)

        found, used = method(steps, replay)
        right += found == s
        wrong += found is not None and found != s
        replays.append(len(used))
        cost.append(sum(steps - t for t in used))
    return {
        "correct": round(right / RUNS, 3),
        "wrong": round(wrong / RUNS, 3),
        "mean_replays": round(mean(replays), 1),
        "mean_steps_regenerated": round(mean(cost), 1),
    }


def main():
    rng, out = random.Random(20261223), {}
    for steps, high, low in ((32, 0.9, 0.1), (32, 0.7, 0.2), (128, 0.7, 0.2)):
        cell = f"steps={steps},success_without_error={high},with_error={low}"
        out[cell] = {
            "bisection_one_replay": measure(rng, single, steps, high, low),
            "bisection_majority_of_9": measure(rng, majority(9), steps, high, low),
            "blame_95": measure(rng, bayes(high, low), steps, high, low),
        }
    wrong_model = {
        "rates_overstated_(0.9,0.1)_true_(0.7,0.2)": measure(rng, bayes(0.9, 0.1), 32, 0.7, 0.2),
        "rates_understated_(0.6,0.4)_true_(0.9,0.1)": measure(rng, bayes(0.6, 0.4), 32, 0.9, 0.1),
        "self_repaired_earlier_error": measure(rng, bayes(0.9, 0.1), 32, 0.9, 0.1, repaired=True),
    }
    save("blame", {"data": "synthetic", "well_specified": out, "misspecified": wrong_model})


if __name__ == "__main__":
    main()
