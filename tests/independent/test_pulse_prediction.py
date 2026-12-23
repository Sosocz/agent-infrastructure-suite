from collections import Counter
from fractions import Fraction
from math import factorial, isclose, log
from random import Random

import pytest
from pydantic import ValidationError

from backend.engines.pulse_prediction import Prediction, predict


def batch_probability(rows, features):
    """Independent integrated beta likelihood using the factorial identity."""
    buckets = {}
    for row in rows:
        if row["failed"] is None:
            continue
        key = tuple(row["signals"].get(f) for f in features)
        buckets.setdefault(key, Counter())[row["failed"]] += 1
    result = Fraction(1)
    for counts in buckets.values():
        s, f = counts[True], counts[False]
        result *= Fraction(
            factorial(2 * s) * factorial(2 * f),
            4 ** (s + f) * factorial(s) * factorial(f) * factorial(s + f),
        )
    return result


def test_prequential_mixture_against_independent_batch_beta_integrals():
    rng = Random(7839)
    contexts = [(), ("a",), ("b",), ("a", "b")]
    for _ in range(60):
        rows = [
            {
                "unit": f"u{i}",
                "signals": {"a": rng.choice(["x", "y"]), "b": rng.choice(["p", "q"])},
                "failed": rng.choice([True, False, None]),
            }
            for i in range(12)
        ]
        result = predict(Prediction(features=["a", "b"], history=rows))
        for i, row in enumerate(rows):
            prior = sum(batch_probability(rows[:i], c) for c in contexts)
            failure = sum(
                batch_probability([*rows[:i], row | {"failed": True}], c) for c in contexts
            )
            assert result["forecasts"][i]["failure_ppm"] == round(1_000_000 * failure / prior)
        likelihoods = [batch_probability(rows, c) for c in contexts]
        mixture = sum(likelihoods) / len(contexts)
        assert isclose(result["log_loss_nats"], -log(float(mixture)), abs_tol=1e-12)
        assert mixture >= max(likelihoods) / len(contexts)
        assert sum(b["count"] for b in result["calibration"]) == result["scored"]


def test_future_outcomes_and_unscored_queries_cannot_change_past_forecast():
    first = {"unit": "a", "signals": {"kind": "x"}, "failed": True}
    later = {"unit": "b", "signals": {"kind": "x"}, "failed": False}
    queries = [{"unit": "q", "signals": {"kind": "x"}}, {"unit": "r", "signals": {"kind": "x"}}]
    spec = Prediction(features=["kind"], history=[first, later], queries=queries)
    result = predict(spec)
    altered = predict(
        Prediction(features=["kind"], history=[first, later | {"failed": True}], queries=queries)
    )
    assert result["forecasts"][:2] == altered["forecasts"][:2]
    assert result["forecasts"][-1]["failure_ppm"] == result["forecasts"][-2]["failure_ppm"]
    missing = predict(
        Prediction(features=["kind"], history=[first | {"failed": None}], queries=queries)
    )
    assert missing["scored"] == 0 and missing["mean_brier"] is None
    assert [r["failure_ppm"] for r in missing["forecasts"]] == [500000] * 3


def test_distinct_units_and_declared_signal_dimensions():
    with pytest.raises(ValidationError):
        Prediction(queries=[{"unit": "q", "signals": {"unknown": "x"}}])
    with pytest.raises(ValidationError):
        Prediction(queries=[{"unit": "q"}, {"unit": "q"}])
    with pytest.raises(ValidationError):
        Prediction(history=[{"unit": "q", "failed": 1}])


def test_windowed_experts_against_prefix_recomputation():
    rows = [{"unit": f"i{i}", "signals": {"a": str(i % 2)}, "failed": i >= 35} for i in range(70)]
    result = predict(Prediction(features=["a"], history=rows, window_size=8))
    experts = [((), None), (("a",), None), ((), 8), (("a",), 8)]
    likelihoods = [Fraction(1)] * len(experts)
    for i, row in enumerate(rows):
        rates = []
        for context, window in experts:
            previous = [
                r["failed"]
                for r in rows[:i]
                if all(r["signals"].get(f) == row["signals"].get(f) for f in context)
            ]
            if window is not None:
                previous = previous[-window:]
            rates.append(Fraction(2 * sum(previous) + 1, 2 * len(previous) + 2))
        p = sum(w * p for w, p in zip(likelihoods, rates, strict=True)) / sum(likelihoods)
        assert result["forecasts"][i]["failure_ppm"] == round(p * 1_000_000)
        likelihoods = [
            w * (p if row["failed"] else 1 - p) for w, p in zip(likelihoods, rates, strict=True)
        ]
    assert result["best_expert"].startswith("window:")
    assert result["regret_nats"] <= log(len(experts)) + 1e-12
