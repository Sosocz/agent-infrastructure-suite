"""S6: the portable engine, and the closed grammar of the discovery test."""

import json
import random

import pytest
from common import HERE, engine

P = engine("portable")


def one(schema, **more):
    return P.run({"tools": [{"name": "t", "schema": schema, **more}]})["tools"][0]


def obj(**props):
    return {
        "type": "object",
        "properties": props,
        "required": list(props),
        "additionalProperties": False,
    }


def test_each_provider_says_no_for_its_own_reasons():
    seen = one(obj(n={"type": "integer", "minimum": 1}, s={"type": "string", "minLength": 2}))[
        "as_is"
    ]
    assert seen["claude"] == {
        "refused": [["/n", "minimum"]],
        "ignored": [["/s", "minLength"]],
        "unstated": [],
    }
    assert seen["openai"]["refused"] == []
    assert seen["gemini"]["ignored"] == [["/s", "minLength"]]


@pytest.mark.parametrize(
    ("schema", "value"),
    [
        (obj(a={"type": "string"}) | {"required": []}, {}),
        (obj(a={}), {"a": [1, {"b": None}]}),
        (
            obj(a={"type": "object", "additionalProperties": {"type": "integer"}}),
            {"a": {"x": 1, "y": 2}},
        ),
        (obj(a={"type": "string"}) | {"additionalProperties": True}, {"a": "x", "free": 3}),
        ({"type": "object", "properties": {}}, {"anything": 1}),
        (
            obj(a={"type": ["string", "object"], "properties": {"b": {"type": "integer"}}}),
            {"a": {"b": 1}},
        ),
        (obj(a={"oneOf": [{"type": "string"}, {"type": "object"}]}), {"a": {"z": 1}}),
    ],
)
def test_what_is_sent_comes_back(schema, value):
    whole = P.original(schema)
    sent = P.send(value, whole)
    new = one(schema, answer=sent)
    assert P.errors(sent, new["schema"]) == []
    assert (new["value"], new["errors"]) == (value, [])
    left = P.inspect(new["schema"])
    assert not any(left[p][o] for p in left for o in left[p])


def test_a_rule_the_provider_ignored_is_caught_after():
    out = one(obj(s={"type": "string", "minLength": 2}), answer={"s": "x"})
    assert out["errors"] == [["/s", "length"]]
    assert out["check_yourself"] == [["/s", "minLength", 2]]


def test_nonsense_answers_are_errors_not_crashes():
    s = obj(a={"type": "object", "additionalProperties": {"type": "integer"}})
    twice = {"a": [{"key": "x", "value": 1}, {"key": "x", "value": 2}]}
    for answer in (twice, {"a": 3}, {"a": [{}]}):
        assert one(s, answer=answer)["errors"]


@pytest.mark.parametrize(
    "schema",
    [
        None,
        {"type": "string"},
        {
            "type": "object",
            "properties": {"a": {"$ref": "#/$defs/a"}},
            "$defs": {"a": {"items": {"$ref": "#/$defs/a"}}},
        },
        obj(a={"type": "object", "patternProperties": {"x": {}}}),
    ],
)
def test_what_it_cannot_promise_it_refuses(schema):
    out = one(schema)
    assert out["portable"] is False and out["why"]


def test_true_is_not_one():
    assert P.errors(True, {"enum": [1]}) and P.errors(1, {"const": True})


def test_the_next_test_is_the_best_one_and_the_verdict_stays_certain():
    from bench_order import exact, expected

    e, rng = engine("settle"), random.Random(3)

    def pick(left, need):
        items = [{"low": 0, "high": 1, "chance": p[i]} for i in left]
        return left[e.settle(items, need, len(left))["ask_first"]]

    for _ in range(15):
        p = [rng.random() for _ in range(5)]
        k = rng.randint(1, 5)
        assert expected(p, k, pick) == pytest.approx(exact(p, k))
    assert e.settle([{"low": 0, "high": 1}], 1, 1)["ask_first"] is None


def test_hidden_schemas_result_is_the_one_shown():
    r = json.loads((HERE / "results/s6_portable_hidden_val.json").read_text("utf-8"))
    assert (
        r["G5b"]["wrong"] == 0
        and json.loads((HERE / "results/s6_portable_hidden.json").read_text("utf-8"))["G5b"][
            "wrong"
        ]
        == 285
    )


def test_the_discovery_grammar_is_closed():
    pytest.importorskip("numpy")
    import importlib.util

    spec = importlib.util.spec_from_file_location("discover", HERE / "s6/discover.py")
    d = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(d)
    for bad in ("__import__('os')", "item.real", "open('x')", "[1]", "lambda: 1", "min(item)", "x"):
        assert d.table(bad) is None
    assert d.table("-left if left < 5 else room") is not None
    assert d.waste(d.table("-left"), [[60, 40, 50, 50]]) == 0
