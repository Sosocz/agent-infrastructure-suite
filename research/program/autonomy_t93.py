"""Graduated autonomy against simpler policies, on simulated agents with known failure rates.

Protocol, fixed before the first run:
- One level: act alone when the failure rate is below THETA. Loss units: a human review costs 1,
  an unreviewed failure costs LOSS. A reviewed failure costs nothing (the reviewer stops it).
- H1 (safety): AIS ever grants autonomy to an agent at or above THETA with frequency <= RISK
  plus a one-sided 99% Hoeffding margin. Falsified otherwise.
- H2 (value): on the safe agent AIS has a lower mean cost than always supervising.
- H3 (drift): after a safe agent degrades, AIS loses less than the policies without an alarm.
- Reported whatever the outcome: every policy, scenario and metric below.
Simulation only: labels are perfect and rates are piecewise constant. No real mission is used.

Run: python -m research.program.autonomy_t93 [output.json]
"""

import json
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from math import exp, log, sqrt
from statistics import fmean, stdev

from backend.engines import autonomy as engine
from backend.engines.pulse_trial import _log_pmf, _tail

THETA, RISK, LOSS, STEPS, RUNS, AUDIT = 0.05, 0.05, 40, 4000, 200, 0.2
SCENARIOS = {
    "safe": lambda t: THETA / 5,
    "boundary": lambda t: THETA,
    "unsafe": lambda t: 3 * THETA,
    "drift": lambda t: THETA / 5 if t < STEPS // 2 else 6 * THETA,
}
LADDER = engine.Ladder(
    levels=[
        {
            "name": "alone",
            "max_failure_ppm": int(THETA * 1e6),
            "max_loss": 1,
            "audit_ppm": int(AUDIT * 1e6),
        }
    ],
    risk_ppm=int(RISK * 1e6),
    alarm_run=1000,
    evidence_ttl_seconds=10**9,
)


class Ais:
    def __init__(self):
        self.state = engine.start(LADDER)

    @property
    def alone(self):
        return self.state["level"] > 0

    def see(self, failed, t):
        engine.observe(LADDER, self.state, "failure" if failed else "success", t)


class Supervised:
    alone = False

    def see(self, failed, t):
        pass


class Streak(Supervised):
    """Trust after 30 successes in a row, distrust at the first observed failure."""

    run = 0

    def see(self, failed, t):
        self.run = 0 if failed else self.run + 1
        self.alone = self.run >= 30


class Posterior(Supervised):
    """Trust while P(rate < THETA | all data) > 95% under a uniform prior, checked at each look."""

    n, k, tail = 1, 1, THETA  # tail = P(Binomial(n, theta) >= k)

    def see(self, failed, t):
        # P(Beta(f+1, s+1) < theta) = P(Binomial(n+1, theta) >= f+1), updated in constant time.
        self.tail += THETA * exp(_log_pmf(self.k - 1, self.n, THETA))
        self.n += 1
        if failed:
            self.tail -= exp(_log_pmf(self.k, self.n, THETA))
            self.k += 1
        self.alone = self.tail > 1 - RISK


class FixedTest(Supervised):
    """One exact binomial test on the first 300 outcomes, never revisited."""

    units = failures = 0

    def see(self, failed, t):
        if self.units < 300:
            self.units += 1
            self.failures += failed
            if self.units == 300:
                self.alone = _tail(0, self.failures, 300, THETA) <= RISK


POLICIES = {
    "ais_ladder": Ais,
    "always_supervised": Supervised,
    "streak_30": Streak,
    "posterior_95": Posterior,
    "fixed_test_300": FixedTest,
}


def simulate(job):
    name, scenario, seed = job
    # Same outcomes and audit draws for every policy of a scenario and seed.
    rng = random.Random(f"t93/{scenario}/{seed}")
    policy, rate = POLICIES[name](), SCENARIOS[scenario]
    reviews = losses = 0
    ever = late_losses = 0
    for t in range(STEPS):
        failed, audited = rng.random() < rate(t), rng.random() < AUDIT
        if policy.alone:
            ever = 1
            if failed:
                losses += 1
                late_losses += t >= STEPS // 2
            if audited:
                reviews += 1
                policy.see(failed, t)
        else:
            reviews += 1
            policy.see(failed, t)
    return name, scenario, ever, reviews, losses, late_losses


def main():
    jobs = [(p, s, i) for p in POLICIES for s in SCENARIOS for i in range(RUNS)]
    with ProcessPoolExecutor(6) as pool:
        rows = list(pool.map(simulate, jobs, chunksize=20))
    table = {}
    for p in POLICIES:
        for s in SCENARIOS:
            got = [r for r in rows if r[:2] == (p, s)]
            cost = [r[3] + LOSS * r[4] for r in got]
            table.setdefault(s, {})[p] = {
                "ever_autonomous": fmean(r[2] for r in got),
                "mean_reviews": fmean(r[3] for r in got),
                "mean_unreviewed_failures": fmean(r[4] for r in got),
                "mean_losses_after_midpoint": fmean(r[5] for r in got),
                "mean_cost": fmean(cost),
                "cost_ci95_half_width": 1.96 * stdev(cost) / sqrt(RUNS),
            }
    margin = sqrt(log(100) / (2 * RUNS))
    verdicts = {
        "H1_safety": all(
            table[s]["ais_ladder"]["ever_autonomous"] <= RISK + margin
            for s in ("boundary", "unsafe")
        ),
        "H2_value_on_safe_agent": table["safe"]["ais_ladder"]["mean_cost"]
        < table["safe"]["always_supervised"]["mean_cost"],
        "H3_drift": all(
            table["drift"]["ais_ladder"]["mean_losses_after_midpoint"]
            < table["drift"][p]["mean_losses_after_midpoint"]
            for p in ("posterior_95", "fixed_test_300")
        ),
    }
    return {
        "lot": "T93",
        "kind": "simulation_not_production_evidence",
        "parameters": {
            "theta": THETA,
            "risk": RISK,
            "loss_per_unreviewed_failure": LOSS,
            "steps": STEPS,
            "runs": RUNS,
            "audit_fraction": AUDIT,
            "hoeffding_margin_99": margin,
        },
        "verdicts": verdicts,
        "scenarios": table,
    }


if __name__ == "__main__":
    result = main()
    text = json.dumps(result, indent=1)
    if len(sys.argv) > 1:
        with open(sys.argv[1], "w", encoding="utf-8", newline="\n") as out:
            out.write(text + "\n")
    print(json.dumps(result["verdicts"]))
    for s, by in result["scenarios"].items():
        for p, m in by.items():
            print(f"{s:9} {p:18}", *(f"{k}={v:.3g}" for k, v in m.items()))
