"""Graduated autonomy: promotion on anytime-valid evidence, demotion by an e-detector.

An agent climbs a ladder of levels for one capability. Level k admits actions up to a declared
loss without prior human approval, on the claim that its failure rate stays below theta_k. The
claim must be earned and is then watched.

Promotion into level k needs an e-value against H0: failure rate >= theta_k. For every q < theta
the likelihood ratio (q/theta)^x ((1-q)/(1-theta))^(1-x) has conditional mean at most 1 whenever
the conditional failure probability is at least theta (the mean is linear in it, equal to 1 at
theta and decreasing). The mixture over a fixed grid is a nonnegative supermartingale, so by
Ville's inequality it ever exceeds j(j+1)/alpha with probability at most alpha/(j(j+1)). Epoch j
counts evidence restarts and these risks sum to alpha. Levels are climbed one at a time with
decreasing theta, so an unsafe agent must first enter the lowest level it does not deserve:
P(ever at any level it does not deserve) <= alpha for a constant or worsening failure rate, with
no union over levels, at any stopping time and any number of looks.

Demotion uses CUSUM e-detectors (Shin, Ramdas and Rinaldo 2023) against H0: rate <= theta_k. The
mean number of audited outcomes before a false alarm is at least 1/beta.

Evidence comes from supervised actions and from randomly audited autonomous ones. The audit draw
is independent of the action, so audited outcomes keep the conditional failure probability of
the stream. Nothing here covers a failure the observer cannot see.
"""

from math import exp, inf, log
from typing import Annotated, Literal

from pydantic import Field, StrictBool, model_validator

from backend.schemas import Id, Input

PPM = 1_000_000
BELOW = (0.0, 0.1, 0.25, 0.5, 0.75)
ABOVE = (1.5, 2.0, 4.0, 8.0)
SLACK = 1e-9  # subtracted from log e-values: floating error never helps a promotion


class Level(Input):
    name: Id
    max_failure_ppm: Annotated[int, Field(strict=True, ge=1, le=500_000)]
    max_loss: Annotated[int, Field(strict=True, ge=0, le=10**12)]
    audit_ppm: Annotated[int, Field(strict=True, ge=1, le=PPM)]
    irreversible: StrictBool = False


class Ladder(Input):
    levels: list[Level] = Field(min_length=1, max_length=8)
    # Probability of ever holding an undeserved level, and mean run between false demotions.
    risk_ppm: Annotated[int, Field(strict=True, ge=1, le=200_000)]
    alarm_run: Annotated[int, Field(strict=True, ge=20, le=10**9)]
    evidence_ttl_seconds: Annotated[int, Field(strict=True, ge=1, le=10**9)]

    @model_validator(mode="after")
    def monotone(self):
        for a, b in zip(self.levels, self.levels[1:], strict=False):
            if not (
                b.max_failure_ppm < a.max_failure_ppm
                and b.max_loss >= a.max_loss
                and b.irreversible >= a.irreversible
            ):
                raise ValueError("levels_must_tighten_rate_as_they_widen_scope")
        if len({x.name for x in self.levels}) != len(self.levels):
            raise ValueError("duplicate_level")
        return self


def _add(values):
    top = max(values)
    return top if top == -inf else top + log(sum(exp(v - top) for v in values))


def _step(q, theta, failed):
    if failed:
        return log(q / theta) if q else -inf
    return log((1 - q) / (1 - theta))


def promotion_log_e(units, failures, theta):
    """log e-value against `failure rate >= theta` after `units` outcomes in this epoch."""
    parts = []
    for scale in BELOW:
        q = theta * scale
        good = (units - failures) * _step(q, theta, False)
        bad = failures * _step(q, theta, True) if failures else 0.0
        parts.append(good + bad)
    return _add(parts) - log(len(BELOW)) - SLACK


def alternatives(theta):
    return [min(theta * m, (1 + theta) / 2) for m in ABOVE]


def alarm_log_e(cusum):
    return _add(cusum) - log(len(ABOVE)) - SLACK


def start(ladder):
    return {
        "level": 0,
        "epoch": 1,
        "units": 0,
        "failures": 0,
        "cusum": None,
        "last_us": None,
        "total_units": 0,
        "total_failures": 0,
    }


def _restart(state, level, reason):
    before = state["level"]
    state.update(level=level, epoch=state["epoch"] + 1, units=0, failures=0, cusum=None)
    return {"type": reason, "from": before, "to": level, "epoch": state["epoch"]}


def threshold(ladder, state):
    return log(state["epoch"] * (state["epoch"] + 1) * PPM / ladder.risk_ppm)


def expire(ladder, state, now_us):
    """Autonomy lapses without recent observed outcomes. Returns the change or None."""
    if state["level"] and now_us - state["last_us"] >= ladder.evidence_ttl_seconds * 1_000_000:
        return _restart(state, 0, "evidence_expired")
    return None


def observe(ladder, state, outcome, at_us, pending=0, renews=True):
    """Fold one observed outcome into `state`. Returns the level changes, in order.

    `pending` audited actions are done but have no outcome yet. A promotion counts them as failures:
    otherwise successes reported first, or failures left unanswered, would buy autonomy. The
    e-value decreases with failures, so it stays below that of the actions in the order they were done.
    An outcome that was never reported does not renew the evidence (`renews`).
    """
    failed = outcome != "success"
    state["total_units"] += 1
    state["total_failures"] += failed
    if renews:
        state["last_us"] = at_us
    if outcome == "critical":
        return [_restart(state, 0, "critical_incident")]
    state["units"] += 1
    state["failures"] += failed
    if state["level"]:
        theta = ladder.levels[state["level"] - 1].max_failure_ppm / PPM
        old = state["cusum"] or [-inf] * len(ABOVE)
        state["cusum"] = [
            max(c, 0.0) + _step(q, theta, failed)
            for c, q in zip(old, alternatives(theta), strict=True)
        ]
        if alarm_log_e(state["cusum"]) >= log(ladder.alarm_run):
            return [_restart(state, state["level"] - 1, "failure_rate_alarm")]
    changes = []
    while state["level"] < len(ladder.levels):
        theta = ladder.levels[state["level"]].max_failure_ppm / PPM
        units, failures = state["units"] + pending, state["failures"] + pending
        if promotion_log_e(units, failures, theta) < threshold(ladder, state):
            break
        state["level"] += 1
        state["cusum"] = None
        changes.append(
            {
                "type": "promotion",
                "from": state["level"] - 1,
                "to": state["level"],
                "epoch": state["epoch"],
            }
        )
    return changes


def admits(level: Level, loss, reversible):
    return loss <= level.max_loss and (reversible or level.irreversible)


def required_level(ladder, loss, reversible):
    """Lowest level whose scope covers the action, or None when a human must always decide."""
    for index, level in enumerate(ladder.levels, 1):
        if admits(level, loss, reversible):
            return index
    return None


def decide(ladder, state, loss, reversible):
    need = required_level(ladder, loss, reversible)
    mode: Literal["autonomous", "supervised"] = (
        "autonomous" if need is not None and need <= state["level"] else "supervised"
    )
    return {"mode": mode, "required_level": need}


def outlook(ladder, state):
    """Evidence so far, and the shortest failure-free path to the next level."""
    report = {
        "level": state["level"],
        "level_name": ladder.levels[state["level"] - 1].name if state["level"] else "supervised",
        "epoch": state["epoch"],
        "units": state["units"],
        "failures": state["failures"],
    }
    if state["level"] < len(ladder.levels):
        following = ladder.levels[state["level"]]
        theta, goal = following.max_failure_ppm / PPM, threshold(ladder, state)
        low, high = 0, 1
        while promotion_log_e(state["units"] + high, state["failures"], theta) < goal:
            low, high = high, high * 2
            if high > 10**9:
                break
        while high - low > 1:
            middle = (low + high) // 2
            if promotion_log_e(state["units"] + middle, state["failures"], theta) < goal:
                low = middle
            else:
                high = middle
        report["next_level"] = following.name
        report["log_e_value"] = round(promotion_log_e(state["units"], state["failures"], theta), 6)
        report["log_threshold"] = round(goal, 6)
        report["successes_needed_without_failure"] = high
    if state["level"] and state["cusum"]:
        report["alarm_log_e_value"] = round(alarm_log_e(state["cusum"]), 6)
        report["alarm_log_threshold"] = round(log(ladder.alarm_run), 6)
    return report


ASSUMPTIONS = [
    "one_ladder_per_agent_and_capability_otherwise_the_risks_add_up",
    "outcomes_correctly_labelled_by_an_independent_observer",
    "constant_or_worsening_conditional_failure_rate_within_an_epoch_for_the_promotion_bound",
    "audit_draw_independent_of_the_action_and_hidden_from_the_agent",
    "supervised_and_autonomous_actions_share_the_failure_rate",
    "unresolved_audited_actions_count_as_failures",
]
