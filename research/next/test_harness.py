"""The mechanism that protects the collections: nothing here calls a model."""

import json
import math

import pytest
from common import HERE, engine
from harness import Harness, Invalid

P = engine("preflight")


def sample(n=40, cut=0, unreadable=0, tokens=100, right=0.7):
    return [
        {
            "task": i,
            "cut": i < cut,
            "unreadable": i < unreadable,
            "tokens": tokens,
            "right": i < right * n,
        }
        for i in range(n)
    ]


def test_bounds_are_exact():
    """Coverage computed in full: the lower bound exceeds the truth with probability at most 5 %."""
    for n, p in ((20, 0.9), (35, 0.6), (40, 0.98)):
        wrong = sum(
            math.comb(n, k) * p**k * (1 - p) ** (n - k)
            for k in range(n + 1)
            if P.bounds(k, n)[0] > p + 1e-9
        )
        assert wrong <= 0.05 + 1e-9
    low, high = P.bounds(0, 10)
    assert low == 0 and math.isclose(high, 1 - 0.05 ** (1 / 10), abs_tol=1e-6)


def test_a_skill_is_shown_absent_or_unknown():
    ask = lambda right, asked: P.run({"arms": {"a": sample()}, "planned": 100, "skills": {"sum": {"right": right, "asked": asked, "needed": 0.9}}})["verdict"]  # fmt: skip
    assert (ask(40, 40), ask(15, 40), ask(10, 10)) == ("go", "stop", "more")
    n = P.questions_needed(0.9)
    assert P.bounds(n, n)[0] >= 0.9 > P.bounds(n - 1, n - 1)[0]


def test_cut_answers_and_uneven_conditions_stop():
    base = {"planned": 300, "settings": {"a": {"limit": 24}, "b": {"limit": 24}}}
    assert P.run(base | {"arms": {"a": sample(), "b": sample()}})["verdict"] == "go"
    assert P.run(base | {"arms": {"a": sample(), "b": sample(cut=4)}})["verdict"] == "stop"
    assert (
        P.run(
            base
            | {
                "arms": {"a": sample(), "b": sample()},
                "settings": {"a": {"limit": 24}, "b": {"limit": 400}},
            }
        )["verdict"]
        == "stop"
    )
    assert (
        P.run(base | {"arms": {"a": sample(), "b": sample(tokens=300)}, "equal_tokens": True})[
            "verdict"
        ]
        == "stop"
    )
    assert P.run(base | {"arms": {"a": sample(), "b": sample(39)}})["verdict"] == "stop"
    assert P.run(base | {"arms": {"a": sample()}, "budget_tokens": 1000})["verdict"] == "stop"


class Model:
    def __init__(self, die_after=10**9):
        self.calls, self.die_after = 0, die_after

    def __call__(self, body):
        if self.calls >= self.die_after:
            raise ConnectionError("the server stopped")
        self.calls += 1
        text = body["messages"][-1]["content"]
        return {
            "choices": [
                {"message": {"content": f"<{len(text)}{self.calls}>"}, "finish_reason": "stop"}
            ],
            "usage": {"prompt_tokens": 3, "completion_tokens": 1},
        }


def walk(h, steps):
    """Each question depends on the answer before: the hard case for a resume."""
    said = ""
    for t in range(steps):
        said = h.ask(f"{t}{said}")["text"]
    return said


def test_an_interrupted_sequence_goes_on_where_it_stopped(tmp_path):
    first = Model(die_after=6)
    h = Harness("m", "x", folder=tmp_path, send=first)
    with pytest.raises(ConnectionError):
        walk(h, 10)
    h.close()
    second = Model()
    h = Harness("m", "x", folder=tmp_path, send=second)
    end = walk(h, 10)
    assert second.calls == 4 and h.reused == 6 and walk(h, 10) == end and second.calls == 4
    h.ask("0", again=1)
    assert second.calls == 5  # a repeat is really asked
    h.close()
    other = Harness("another model", "x", folder=tmp_path, send=second)
    other.ask("0")
    assert second.calls == 6
    other.close()


def test_a_void_arm_stops_everything_as_soon_as_it_is_certain(tmp_path):
    h = Harness("m", "x", folder=tmp_path, send=Model())
    h.planned = {"a": 100, "b": 100}
    h.note("a", True)
    h.note("a", True)
    h.note("b", False)
    with pytest.raises(Invalid):
        h.note("a", True)
    with pytest.raises(Invalid):
        h.ask("anything")
    h.close()


def test_a_hopeless_sample_stops_after_a_few_answers(tmp_path):
    h = Harness("m", "x", folder=tmp_path, send=Model())
    with pytest.raises(Invalid):
        for n in range(80):
            h.note("a", n % 2)  # one answer in two is cut, as in the first run of R1
    assert h.seen["a"] == 10
    h.close()
    h = Harness("m", "x", folder=tmp_path, send=Model())
    for n in range(300):
        h.note("a", n in (0, 1, 200))  # an odd start is forgiven, and one in a hundred is accepted
    h.close()


def test_no_go_no_collection(tmp_path, monkeypatch):
    import harness

    (tmp_path / "data").mkdir()
    monkeypatch.setattr(harness, "HERE", tmp_path)
    h = Harness("m", "x", folder=tmp_path, send=Model())
    with pytest.raises(Invalid):
        h.qualify({"arms": {"a": sample(cut=9)}, "planned": 300})
    assert json.loads((tmp_path / "data" / "preflight-x-m.json").read_text())["verdict"] == "stop"
    h.qualify({"arms": {"a": sample()}, "planned": 300})
    assert h.planned == {"a": 300}
    h.close()


def test_page_examples():
    page = json.loads((HERE / "bricks/preflight/lab.json").read_text("utf-8"))
    assert [P.run(e["payload"])["verdict"] for e in page["examples"]] == ["stop", "stop", "go"]
