"""Collective Pulse (Dawid-Skene): recovery under its assumptions, and the warning when they fail."""

import random

import pytest

from backend.engines.pulse_collective import estimate

CLASSES = ["a", "b", "c"]


def simulate(rng, accuracies, items, clones=()):
    truth, answers = {}, {}
    for i in range(items):
        t = rng.choice(CLASSES)
        truth[i], votes = t, {}
        for name, acc in accuracies.items():
            right = rng.random() < acc
            votes[name] = t if right else rng.choice([c for c in CLASSES if c != t])
        for clone, source in clones:  # a copy answers exactly like its source
            votes[clone] = votes[source]
        answers[i] = votes
    return truth, answers


def test_recovers_independent_reliabilities_and_beats_majority():
    rng = random.Random(82)
    acc = {"m1": 0.95, "m2": 0.85, "m3": 0.75, "m4": 0.65, "m5": 0.60}
    truth, answers = simulate(rng, acc, 2000)
    got = estimate(answers, CLASSES)
    for name, true in acc.items():
        assert got["reliability"][name] == pytest.approx(true, abs=0.03), name
    ds = sum(got["items"][i] == truth[i] for i in truth) / len(truth)
    majority = sum(
        max(CLASSES, key=lambda c: (list(answers[i].values()).count(c), c)) == truth[i]
        for i in truth
    ) / len(truth)
    assert ds > majority  # weighting by estimated reliability helps
    assert not any(w["flagged"] for w in got["dependence_warning"].values())
    assert got["counts_as_verified"] is False and got["can_execute"] is False


def test_correlated_copies_fool_the_estimate_but_raise_the_warning():
    rng = random.Random(83)
    acc = {"weak": 0.55, "good1": 0.9, "good2": 0.9}
    _, answers = simulate(rng, acc, 1500, clones=[("copy1", "weak"), ("copy2", "weak")])
    got = estimate(answers, CLASSES)
    # Three identical voices outweigh two good ones: the weak agent is overrated.
    assert got["reliability"]["weak"] > acc["weak"] + 0.2
    # The triplet check flags every copy. It does not localize: honest agents that share
    # triplets with the copies are flagged too, so the warning says "not independent", not who.
    flagged = {a for a, w in got["dependence_warning"].items() if w["flagged"]}
    assert {"weak", "copy1", "copy2"} <= flagged, got["dependence_warning"]


def test_asymmetric_independent_agents_are_flagged_too():
    """Counter-example by Codex2: deterministic, conditionally independent agents with asymmetric
    confusions are flagged. The check is a deviation from the symmetric model, not a dependence
    test."""
    maps = [(0, 0, 2), (0, 1, 0), (0, 1, 1), (0, 1, 2)]
    answers = {i: {f"m{n}": CLASSES[m[i % 3]] for n, m in enumerate(maps)} for i in range(300)}
    got = estimate(answers, CLASSES)
    assert any(w["flagged"] for w in got["dependence_warning"].values())


def test_input_checks():
    with pytest.raises(ValueError, match="need_two_agents"):
        estimate({1: {"x": "a"}}, CLASSES)
    with pytest.raises(ValueError, match="unknown_class"):
        estimate({1: {"x": "a", "y": "z"}}, CLASSES)
    with pytest.raises(ValueError, match="need_two_distinct_classes"):
        estimate({1: {"x": "a", "y": "a"}}, ["a"])
    with pytest.raises(ValueError, match="need_two_distinct_classes"):
        estimate({1: {"x": "a", "y": "a"}}, ["a", "a"])
    with pytest.raises(ValueError, match="need_one_iteration"):
        estimate({1: {"x": "a", "y": "a"}}, CLASSES, iterations=0)
