"""S6, test K: the engine that reads an answer and names the settings it ignored."""

import json
import random

import host
import pytest
from common import HERE, engine

E = engine("promises")
TOOL = lambda n, **more: {"type": "function", "function": {"name": n, "parameters": {"type": "object", "properties": {"city": {"type": "string", "enum": ["Rome"]}}, "required": ["city"]}} | more}  # fmt: skip


def answer(content=None, calls=(), finish="stop", **more):
    calls = [{"type": "function", "function": {"name": n, "arguments": a}} for n, a in calls]
    return {"choices": [{"finish_reason": finish, "message": {"content": content, "tool_calls": calls}} | more], "usage": {"completion_tokens": 7}}  # fmt: skip


def schema(rule, strict=True):
    return {"response_format": {"type": "json_schema", "json_schema": {"name": "a", "strict": strict, "schema": rule}}}  # fmt: skip


def read(request, response):
    return E.run({"request": request, "response": response})


@pytest.mark.parametrize(
    ("request_", "good", "bad", "setting"),
    [
        ({"max_tokens": 7}, answer("x"), None, "max_tokens"),
        ({"max_tokens": 6}, None, answer("x"), "max_tokens"),
        ({"stop": ["the"]}, answer("a sea"), answer("the sea"), "stop"),
        ({"n": 2}, None, answer("x"), "n"),
        ({"logprobs": True}, answer("x", logprobs={"content": [{}]}), answer("x"), "logprobs"),
        ({"response_format": {"type": "json_object"}}, answer("{}"), answer("[]"), "response_format"),
        (schema({"type": "integer", "multipleOf": 7}), answer("14"), answer("15"), "response_format"),
        (schema({"type": "string", "format": "email"}), answer('"a@b.c"'), answer('"a"'), "response_format"),
        ({"tools": [TOOL("a"), TOOL("b")], "tool_choice": "none"}, answer("x"), answer(calls=[("a", "{}")]), "tool_choice"),
        ({"tools": [TOOL("a"), TOOL("b")], "tool_choice": "required"}, answer(calls=[("a", "{}")]), answer("x"), "tool_choice"),
        ({"tools": [TOOL("a"), TOOL("b")], "tool_choice": {"type": "function", "function": {"name": "b"}}}, answer(calls=[("b", "{}")]), answer(calls=[("a", "{}")]), "tool_choice"),
        ({"tools": [TOOL("a")], "parallel_tool_calls": False}, answer(calls=[("a", "{}")]), answer(calls=[("a", "{}")] * 2), "parallel_tool_calls"),
        ({"tools": [TOOL("a", strict=True)]}, answer(calls=[("a", '{"city":"Rome"}')]), answer(calls=[("a", '{"city":"Oslo"}')]), "strict"),
        ({"tools": [TOOL("a")]}, None, answer(calls=[("zzz", "{}")]), "tools"),
    ],
)  # fmt: skip
def test_a_broken_promise_is_named_and_a_kept_one_is_not(request_, good, bad, setting):
    if good:
        r = read(request_, good)
        assert (r["broken"], setting in r["kept"]) == ([], True)
    if bad:
        r = read(request_, bad)
        assert [b["setting"] for b in r["broken"]] == [setting]
        assert not r["all_kept"]


def test_what_one_answer_cannot_show_is_said():
    r = read({"temperature": 0, "seed": 3, "made_up": 1, "tools": None}, answer("x"))
    assert [c["setting"] for c in r["cannot_tell"]] == ["seed", "temperature"]
    assert (r["unknown"], r["broken"]) == (["made_up"], [])
    cut = read(schema({"type": "object"}), answer('{"a"', finish="length"))
    assert (cut["broken"], cut["cannot_tell"][0]["why"]) == ([], "the answer was cut short")
    assert read(schema({"type": "object"}, strict=False), answer("hello"))["broken"] == []
    odd = read(schema({"type": "object", "patternProperties": {}}), answer("{}"))
    assert "patternProperties" in odd["cannot_tell"][0]["why"]


def test_an_empty_answer_is_not_a_refusal():
    for nothing in ("", "data: [DONE]\n", {"choices": []}):
        r = read({}, nothing)
        assert (r["empty"], r["refused"], r["all_kept"]) == (True, False, False)
    r = read({}, {"error": {"code": 400}})
    assert (r["empty"], r["refused"], r["all_kept"]) == (False, True, False)


def test_a_stream_is_put_back_together():
    event = lambda **d: "data: " + json.dumps({"choices": [{"index": 0, "finish_reason": d.pop("end", None), "delta": d}]})  # fmt: skip
    call = lambda text, **f: event(tool_calls=[{"index": 0, "function": {"arguments": text} | f}])
    lines = [event(role="assistant", content=None), call("", name="a"), call('{"city"'), call(':"Oslo"}'), event(end="tool_calls"), 'data: {"choices":[],"usage":{"completion_tokens":9}}', "data: [DONE]"]  # fmt: skip
    asked = {"tools": [TOOL("a")], "max_tokens": 8, "tool_choice": "none"}
    r = read(asked, "\n\n".join(lines))
    assert [b["setting"] for b in r["broken"]] == ["max_tokens", "tool_choice"]
    assert r["unfit_calls"] == [{"tool": "a", "seen": "enum at /city"}]
    half = read(asked | {"tool_choice": "required"}, "\n\n".join(lines[:1]))
    assert (half["broken"], half["cannot_tell"][-1]["why"]) == ([], "the answer was cut short")
    assert read(asked, 'data: {"error": {"message": "busy"}}')["refused"]


def test_what_an_independent_reader_found():
    """Codex2 wrote its own judge from the public standards, without reading these tests: five disagreements, all ours."""
    fit = lambda rule, text, **more: read({"tools": [{"type": "function", "function": {"name": "a", "parameters": {"properties": {"x": rule}} | more}}]}, answer(calls=[("a", text)]))["unfit_calls"]  # fmt: skip
    assert fit({"maximum": 1}, '{"x":1.00000000000000001}') and not fit({"maximum": 1}, '{"x":1.0}')
    union = {"$defs": {"U": {"anyOf": [{"type": "number"}, {"type": "string"}]}}}
    to = {"$ref": "#/$defs/U/anyOf/1"}
    assert fit(to, '{"x":11}', **union) and not fit(to, '{"x":"11"}', **union)
    assert fit({"format": "date-time"}, '{"x":"2024-02-29T12:30:00+00:60"}')
    split = 'data: {"choices":[{"index":0,"finish_reason":"stop",\ndata: "delta":{"content":"a\u2028b"}}]}\n\ndata: [DONE]\n\n'
    whole = E.assemble(split)
    assert (whole["choices"][0]["message"]["content"], whole["ended"]) == ("a\u2028b", True)
    begun = 'data: {"choices":[{"index":0,"delta":{"content":"a"}}]}\n\n'
    assert read({"n": 2}, begun)["cannot_tell"] == [
        {"setting": "n", "why": "the answer was cut short"}
    ]
    assert [b["setting"] for b in read({"n": 2}, begun + "data: [DONE]\n\n")["broken"]] == ["n"]
    two = lambda used: {"choices": answer("x")["choices"] * 2, "usage": {"completion_tokens": used}}
    assert [("max_tokens" in read({"n": 2, "max_tokens": 3}, two(u))["kept"]) for u in (3, 5)] == [
        True,
        False,
    ]
    assert read({"n": 2, "max_tokens": 3}, two(7))["broken"]


def test_numbers_a_float_cannot_hold():
    big = answer("1e400")
    assert read(schema({"type": "integer", "minimum": 3}), big)["all_kept"]
    assert read(schema({"enum": [0.1]}), answer("0.10"))["all_kept"]
    assert read(schema({"type": "number"}), answer("NaN"))["broken"]


def test_a_refusal_is_not_a_broken_promise():
    r = read({"n": 2}, {"error": {"message": "n is not supported"}})
    assert (r["refused"], r["broken"], r["all_kept"]) == (True, [], False)


def test_a_rule_openai_never_promised_is_marked():
    one = read(schema({"type": "array", "uniqueItems": True}), answer("[1,1]"))["broken"][0]
    assert one["beyond_openai"] is True


def test_a_schema_that_contains_itself_is_followed():
    s = {"$ref": "#/$defs/n", "$defs": {"n": {"type": "object", "properties": {"next": {"$ref": "#/$defs/n"}}, "additionalProperties": False}}}  # fmt: skip
    assert read(schema(s), answer('{"next":{"next":{}}}'))["broken"] == []
    assert read(schema(s), answer('{"next":{"other":1}}'))["broken"][0]["rules"] == [["/next/other", "additionalProperties"]]  # fmt: skip


@pytest.mark.parametrize(
    ("form", "good", "bad"),
    [
        ("date", ["0000-01-01", "0000-02-29", "2024-02-29"], ["2023-02-29", "24-01-01", "2024-1-1", "tomorrow"]),
        ("time", ["23:59:60Z", "10:00:00.5+02:00"], ["25:00:00Z", "10:00:00"]),
        ("date-time", ["2024-01-01T10:00:00Z", "1990-12-31t23:59:60z"], ["2024-01-01", "2024-13-01T10:00:00Z"]),
        ("duration", ["P1D", "PT5M", "P2W"], ["P", "PT", "5 days"]),
        ("hostname", ["a.b", "localhost"], ["-a", "a..b"]),
        ("ipv4", ["1.2.3.4"], ["1.2.3"]), ("ipv6", ["::1"], ["1.2.3.4"]),
        ("uuid", ["123e4567-e89b-12d3-a456-426614174000"], ["123"]), ("email", ["a@b.c"], ["tomorrow", "a b@c"]),
    ],
)  # fmt: skip
def test_formats_follow_their_standard_not_python(form, good, bad):
    errors = lambda v: E.Reader({}).errors(v, {"type": "string", "format": form})
    assert [v for v in good if errors(v)] == []
    assert [v for v in bad if not errors(v)] == []


def test_same_verdict_as_the_reference_library():
    jsonschema = pytest.importorskip("jsonschema")
    rng = random.Random(1)

    def rule(d=0):
        k = rng.randrange(8 if d < 2 else 5)
        if k == 0:
            return {"type": "integer", "minimum": rng.randint(0, 3), "multipleOf": rng.randint(1, 3)}  # fmt: skip
        if k == 1:
            return {"type": "string", "minLength": rng.randint(0, 2), "maxLength": 3}
        if k == 2:
            return {"enum": rng.sample([0, 1, True, False, None, "a", 1.0, [1], {}], 3)}
        if k == 3:
            return {"type": ["number", "null"], "exclusiveMaximum": 3}
        if k == 4:
            return {"not": {"const": rng.choice([0, 1, True, "a"])}}
        if k == 5:
            return {"type": "array", "items": rule(d + 1), "minItems": 1, "uniqueItems": rng.random() < 0.5}  # fmt: skip
        if k == 6:
            return {rng.choice(["anyOf", "oneOf", "allOf"]): [rule(d + 1), rule(d + 1)]}
        return {"type": "object", "properties": {"a": rule(d + 1)}, "required": ["a"][: rng.randint(0, 1)], "additionalProperties": rng.choice([False, True, rule(d + 1)])}  # fmt: skip

    def value(d=0):
        k = rng.randrange(8 if d < 2 else 6)
        if k < 6:
            return rng.choice([0, 1, 2, 3, 6, 1.0, 2.5, True, False, None, "", "a", "abcd"])
        return [value(d + 1) for _ in range(rng.randint(0, 3))] if k == 6 else {x: value(d + 1) for x in rng.sample("ab", rng.randint(0, 2))}  # fmt: skip

    seen = [0, 0]
    for _ in range(4000):
        s, v = rule(), value()
        truth = jsonschema.Draft202012Validator(s).is_valid(v)
        assert (not E.Reader(s).errors(v, s)) == truth, (s, v)
        seen[truth] += 1
    assert min(seen) > 400


def test_the_host_runs_it_and_the_recorded_answers_agree():
    done = host.run("promises", {"request": {"n": 2}, "response": answer("x")})
    assert done["result"]["summary"] == "n: 1 answers for 2"
    kept = json.loads((HERE / "results/s6_promises.json").read_text("utf-8"))
    import bench_promises

    for server, before in kept["servers"].items():
        assert json.loads(json.dumps(bench_promises.read(server))) == before


def test_a_partial_tool_list_says_cannot_tell():
    asked = {"tools": [TOOL("weather")]}
    said = answer(calls=[("population", '{"city":"Rome"}')], finish="tool_calls")
    assert read(asked, said)["broken"][0]["setting"] == "tools"
    partial = E.run({"request": asked, "response": said, "tools_complete": False})
    assert not partial["broken"] and partial["all_kept"]
    assert partial["cannot_tell"] == [
        {"setting": "tools", "why": "the tool list given may be partial"}
    ]
    # A tool that was listed is still checked against its schema.
    wrong = answer(calls=[("weather", '{"city":"Oslo"}')], finish="tool_calls")
    assert E.run({"request": asked, "response": wrong, "tools_complete": False})["unfit_calls"]
    with pytest.raises(ValueError):
        E.run({"request": asked, "response": said, "tools_complete": "no"})
