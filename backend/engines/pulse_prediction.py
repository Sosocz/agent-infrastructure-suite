"""Prequential failure forecasts from a declared sequence of passive observations."""

from collections import defaultdict, deque
from fractions import Fraction
from math import fsum, log
from typing import Annotated

from pydantic import Field, StrictBool, model_validator

from backend.schemas import Id, Input

PPM = 1_000_000


class Query(Input):
    unit: Id
    signals: dict[Id, Id] = Field(default_factory=dict, max_length=8)


class Observation(Query):
    failed: StrictBool | None


class Prediction(Input):
    features: list[Id] = Field(default_factory=list, max_length=8)
    window_size: Annotated[int, Field(strict=True, ge=2, le=512)] | None = 32
    history: list[Observation] = Field(default_factory=list, max_length=512)
    queries: list[Query] = Field(default_factory=list, max_length=64)

    @model_validator(mode="after")
    def fixed_features_and_units(self):
        features = set(self.features)
        if len(features) != len(self.features):
            raise ValueError("duplicate_feature")
        rows = [*self.history, *self.queries]
        if len({r.unit for r in rows}) != len(rows):
            raise ValueError("duplicate_unit")
        if any(not r.signals.keys() <= features for r in rows):
            raise ValueError("undeclared_feature")
        return self


def _ppm(probability):
    return round(probability * PPM)


def _log_fraction(value):
    return log(value.numerator) - log(value.denominator)


def predict(spec: Prediction):
    """Uniform Bayesian mixture over a fixed finite set of KT context models.

    Each expert uses the beta(1/2,1/2) Bernoulli predictive in its own bucket.
    Exact rational sequence likelihoods determine the mixture weights. Earlier
    rows are predicted before their outcomes are processed. Missing outcomes
    and forecast queries never update counts or likelihoods.
    """
    features = sorted(spec.features)
    contexts = {"global": (), **{f"factor:{f}": (f,) for f in features}}
    if len(features) > 1:
        contexts["joint"] = tuple(features)
    windowed = set()
    if spec.window_size is not None:
        rolling = {f"window:{name}": fields for name, fields in contexts.items()}
        windowed = set(rolling)
        contexts.update(rolling)
    counts = {name: defaultdict(lambda: [0, 0]) for name in contexts}
    windows = {name: defaultdict(deque) for name in windowed}
    weights = dict.fromkeys(contexts, Fraction(1))
    brier = {name: [] for name in contexts}
    mixture_brier = []
    forecasts = []
    calibration = defaultdict(list)

    def forecast(signals):
        keys = {name: tuple(signals.get(f) for f in context) for name, context in contexts.items()}
        rates = {}
        for name, key in keys.items():
            failures, total = counts[name].get(key, (0, 0))
            rates[name] = Fraction(2 * failures + 1, 2 * total + 2)
        total_weight = sum(weights.values())
        rate = sum(weights[name] * p for name, p in rates.items()) / total_weight
        return rate, rates, keys

    for row in spec.history:
        probability, rates, keys = forecast(row.signals)
        forecasts.append(
            {"unit": row.unit, "failure_ppm": _ppm(probability), "scored": row.failed is not None}
        )
        if row.failed is None:
            continue
        y = int(row.failed)
        mixture_brier.append((float(probability) - y) ** 2)
        calibration[int(probability * 10)].append((float(probability), y))
        for name, rate in rates.items():
            weights[name] *= rate if y else 1 - rate
            bucket = counts[name][keys[name]]
            bucket[0] += y
            bucket[1] += 1
            if name in windowed:
                queue = windows[name][keys[name]]
                queue.append(y)
                if len(queue) > spec.window_size:
                    bucket[0] -= queue.popleft()
                    bucket[1] -= 1
            brier[name].append((float(rate) - y) ** 2)

    for row in spec.queries:
        probability, _, _ = forecast(row.signals)
        forecasts.append({"unit": row.unit, "failure_ppm": _ppm(probability), "scored": False})
    observed = len(mixture_brier)
    total_weight = sum(weights.values())
    likelihood = total_weight / len(weights)
    best = max(sorted(weights), key=weights.get)
    # Exact likelihood inequality; the logarithmic metrics are presentation values.
    assert likelihood * len(weights) >= weights[best]
    return {
        "model": "pulse_kt_mixture_v1",
        "window_size": spec.window_size,
        "forecasts": forecasts,
        "scored": observed,
        "missing": len(spec.history) - observed,
        "log_loss_nats": -_log_fraction(likelihood),
        "mean_brier": fsum(mixture_brier) / observed if observed else None,
        "calibration": [
            {
                "bin_lower_ppm": k * 100_000,
                "count": len(rows),
                "mean_predicted_failure_ppm": round(PPM * fsum(p for p, _ in rows) / len(rows)),
                "observed_failure_ppm": _ppm(Fraction(sum(y for _, y in rows), len(rows))),
            }
            for k, rows in sorted(calibration.items())
        ],
        "experts": {
            name: {
                "posterior_weight_ppm": _ppm(weight / total_weight),
                "log_loss_nats": -_log_fraction(weight),
                "mean_brier": fsum(brier[name]) / observed if observed else None,
            }
            for name, weight in weights.items()
        },
        "best_expert": best,
        "regret_nats": _log_fraction(weights[best] / likelihood),
        "regret_upper_nats": log(len(weights)),
        "assumptions": [
            "caller_declared_chronological_order",
            "signals_available_before_outcome",
            "fixed_expert_family_and_uniform_prior",
            "only_counted_outcomes_scored",
            "regret_bound_for_internal_unrounded_probabilities",
        ],
        "can_execute": False,
    }
