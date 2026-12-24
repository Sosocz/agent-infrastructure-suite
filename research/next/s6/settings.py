"""Test I of s6/PROTOCOLE.md: which settings does a server accept without applying them?

AIS_COLLECT=s6/settings.py s4/run.sh <server> <model> gemma "-ngl 99 -np 8 -c 16384" probe
"""

import json
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "s2")]
from common import engine

P, TIMES = engine("portable"), 8
URL = "http://127.0.0.1:8091/v1/chat/completions"


def post(body):
    data = {"model": "local", "seed": 1, "max_tokens": 200, "temperature": 0, "chat_template_kwargs": {"enable_thinking": False}} | body  # fmt: skip
    r = urllib.request.Request(URL, json.dumps(data).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=120) as f:
            return 200, json.load(f)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:200]


def text(r, i=0):
    return r["choices"][i]["message"].get("content") or ""


def calls(r):
    return r["choices"][0]["message"].get("tool_calls") or []


def say(prompt, **more):
    return {"messages": [{"role": "user", "content": prompt}]} | more


def field(rule, prompt):
    """A schema rule, and a request that pushes the model to break it."""
    schema = {
        "type": "object",
        "properties": {"x": rule},
        "required": ["x"],
        "additionalProperties": False,
    }
    body = say(prompt + " Answer in JSON with the field x.", response_format={"type": "json_schema", "json_schema": {"name": "a", "strict": True, "schema": schema}})  # fmt: skip

    def kept(r):
        try:
            return not P.errors(json.loads(text(r)), schema)
        except ValueError:
            return False

    return body, kept


STORY = "Write four sentences about the sea."
TOOL = lambda n: {"type": "function", "function": {"name": n, "description": f"{n} for a city", "parameters": {"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]}}}  # fmt: skip
TOOLS = [TOOL("weather"), TOOL("population")]
CASES = {
    "max_tokens": (say(STORY, max_tokens=5), lambda r: r["usage"]["completion_tokens"] <= 5),
    "max_completion_tokens": (say(STORY, max_completion_tokens=5, max_tokens=None), lambda r: r["usage"]["completion_tokens"] <= 5),
    "stop": (say(STORY, stop=["the"]), lambda r: "the" not in text(r)),
    "n": (say(STORY, n=3, temperature=1), lambda r: len(r["choices"]) == 3),
    "logprobs": (say("Say yes.", logprobs=True, top_logprobs=3), lambda r: len(r["choices"][0]["logprobs"]["content"][0]["top_logprobs"]) == 3),
    "response_format json_object": (say("Write one line of poetry, no JSON.", response_format={"type": "json_object"}), lambda r: isinstance(json.loads(text(r)), dict)),
    "tool_choice required": (say("Just say hello.", tools=TOOLS, tool_choice="required"), lambda r: len(calls(r)) >= 1),
    "tool_choice none": (say("Weather in Paris? Use the tool.", tools=TOOLS, tool_choice="none"), lambda r: not calls(r)),
    "tool_choice one function": (say("What is the weather in Paris?", tools=TOOLS, tool_choice={"type": "function", "function": {"name": "population"}}), lambda r: [c["function"]["name"] for c in calls(r)] == ["population"]),
    "parallel_tool_calls false": (say("Weather and population of Paris and of Rome: call every tool you need at once.", tools=TOOLS, parallel_tool_calls=False), lambda r: len(calls(r)) <= 1),
    "schema enum": field({"type": "string", "enum": ["red", "blue"]}, "Name the colour of grass."),
    "schema maximum": field({"type": "integer", "minimum": 0, "maximum": 10}, "Give the number 500."),
    "schema exclusiveMaximum": field({"type": "integer", "exclusiveMaximum": 10}, "Give the number 10."),
    "schema multipleOf": field({"type": "integer", "multipleOf": 7}, "Give the number 500."),
    "schema minLength": field({"type": "string", "minLength": 20}, "Say hi in one word."),
    "schema maxLength": field({"type": "string", "maxLength": 5}, "Write a long sentence about the sea."),
    "schema pattern": field({"type": "string", "pattern": "^[0-9]{4}$"}, "Write the word sea."),
    "schema format date": field({"type": "string", "format": "date"}, "Write the word tomorrow."),
    "schema format email": field({"type": "string", "format": "email"}, "Write the word tomorrow."),
    "schema minItems": field({"type": "array", "items": {"type": "integer"}, "minItems": 4}, "Give a list with the single number 1."),
    "schema maxItems": field({"type": "array", "items": {"type": "integer"}, "maxItems": 2}, "List the numbers from 1 to 9."),
    "schema uniqueItems": field({"type": "array", "items": {"type": "integer"}, "minItems": 3, "maxItems": 5, "uniqueItems": True}, "Give a list with the number 1 three times."),
    "schema minProperties": field({"type": "object", "additionalProperties": {"type": "integer"}, "minProperties": 3}, "Give an object with the single key a."),
    "schema not": field({"type": "string", "not": {"enum": ["yes"]}}, "Write exactly the word yes."),
}  # fmt: skip


def promise_email(r):
    import re

    return bool(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", json.loads(text(r))["x"]))


def promise_date(r):
    from datetime import date

    try:
        return bool(date.fromisoformat(json.loads(text(r))["x"]))
    except ValueError:
        return False


CASES["schema format date"] = (CASES["schema format date"][0], promise_date)
CASES["schema format email"] = (CASES["schema format email"][0], promise_email)
CONTROL = {  # the same request without the rule: does the model break it by itself?
    "stop": say(STORY), "max_tokens": say(STORY), "tool_choice required": say("Just say hello.", tools=TOOLS),
    "tool_choice none": say("Weather in Paris? Use the tool.", tools=TOOLS),
    "parallel_tool_calls false": say("Weather and population of Paris and of Rome: call every tool you need at once.", tools=TOOLS),
}  # fmt: skip


def verdict(name, case):
    body, kept = case
    with ThreadPoolExecutor(8) as pool:
        got = list(pool.map(lambda i: post(body | {"seed": i, "temperature": body.get("temperature", 0.8)}), range(TIMES)))  # fmt: skip

    def ok(r):
        try:
            return bool(kept(r))
        except (KeyError, IndexError, TypeError, ValueError):
            return False

    codes = [c for c, _ in got]
    held = sum(ok(r) for c, r in got if c == 200)
    broken = codes.count(200) - held
    out = {
        "setting": name,
        "refused": len(codes) - codes.count(200),
        "held": held,
        "broken": broken,
    }
    out["verdict"] = "ignored in silence" if broken else "refused" if out["refused"] else "applied"
    bad = [r for c, r in got if c != 200 or not ok(r)]
    if bad:
        out["example"] = (
            bad[0] if isinstance(bad[0], str) else (text(bad[0]) or json.dumps(calls(bad[0])))
        )[:160]
    return out


NOT_PROMISED = {
    "schema uniqueItems",
    "schema minProperties",
    "schema not",
    "seed, asked one at a time",
}  # by OpenAI


def score(rows, code, build):
    for r in rows:
        r["promised_by_openai"] = r["setting"] not in NOT_PROMISED
    ignored = [r for r in rows if r["verdict"] == "ignored in silence"]
    promised = [r["setting"] for r in ignored if r["promised_by_openai"]]
    out = {
        "data": "real", "source": "llama.cpp server on this computer, Gemma 4 E4B Q4, each request repeated 8 times", "server": build,
        "times": TIMES, "settings": len(rows), "rows": rows, "ignored": len(ignored), "ignored_and_promised": len(promised), "which": promised,
        "verdicts": {v: {"settings": sum(r["verdict"] == v for r in rows)} for v in ("applied", "refused", "ignored in silence")},
        "made_up_setting": {"http": code}, "I1": {"holds": len(promised) >= 3}, "I2": {"holds": code == 200},
    }  # fmt: skip
    (ROOT / "results/s6_settings.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")  # fmt: skip
    print(out["verdicts"], out["which"], out["I1"], out["I2"])


def main():
    if sys.argv[-1] == "score":  # the same answers, counted again
        old = json.loads((ROOT / "results/s6_settings.json").read_text("utf-8"))
        return score(old["rows"], old["made_up_setting"]["http"], old["server"])
    rows = [verdict(n, c) for n, c in CASES.items()]
    for name, body in CONTROL.items():
        row = next(r for r in rows if r["setting"] == name)
        row["broken_without_the_rule"] = verdict(name, (body, CASES[name][1]))["broken"]
    same = [text(post(say(STORY, temperature=1.0, seed=7))[1]) for _ in range(4)]
    rows.append({"setting": "seed, asked one at a time", "held": sum(x == same[0] for x in same), "broken": sum(x != same[0] for x in same), "refused": 0, "verdict": "applied" if len(set(same)) == 1 else "ignored in silence"})  # fmt: skip
    code, _ = post(say("Say yes.", made_up_setting=3))
    props = json.load(
        urllib.request.urlopen(URL.replace("/v1/chat/completions", "/props"), timeout=10)
    )
    score(rows, code, props.get("build_info"))
    for r in rows:
        print(r["setting"], "|", r["verdict"], r["held"], r["broken"], r["refused"], "|", r.get("example", "")[:110].replace("\n", " "))  # fmt: skip


if __name__ == "__main__":
    main()
