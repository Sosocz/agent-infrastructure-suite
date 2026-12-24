"""G1, G2, G3 of s6/PROTOCOLE.md: the tools of AIS in front of three families of AI, judged by code written by others.

    uv run --no-project --python 3.12 --with-requirements s6/requirements.txt python bench_portable.py

Judges: `jsonschema` (MIT) for what a schema accepts, and `lint_schema`, OpenAI's offline checker (Apache-2.0, not copied here).
Put examples/check_job_inputs.py and examples/job_input_rules.json of openai-python, commit 222b5549, in s6/raw first.
"""

import importlib.util
import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path[:0] = [str(HERE), str(HERE / "s2"), str(HERE.parents[1] / "sdk/python")]
from common import engine, save

P, SEED, VALUES = engine("portable"), 6062026, 60
WORDS = ("", "a", "b7", "2026-12-24", "a" * 64, "x y", "é")


def lint():
    spec = importlib.util.spec_from_file_location("official", HERE / "s6/raw/check_job_inputs.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m.lint_schema


def value(s, rng, depth=0):
    """A value that often fits the schema, and often just misses it."""
    if rng.random() < 0.04:
        return rng.choice([None, True, 0, -1, 1.5, "a", [], {}, [1], {"a": 1}])
    if "const" in s:
        return s["const"]
    if "enum" in s:
        return rng.choice(s["enum"])
    for k in ("anyOf", "oneOf", "allOf"):
        if k in s and not P.types(s) and "properties" not in s:
            return value(rng.choice(s[k]), rng, depth)
    t = rng.choice(
        P.types(s) or ["object" if "properties" in s else rng.choice(["string", "integer", "null"])]
    )
    if t == "object":
        out = {k: value(x, rng, depth + 1) for k, x in (s.get("properties") or {}).items() if rng.random() < (0.98 if k in (s.get("required") or []) else 0.5)}  # fmt: skip
        extra = s.get("additionalProperties", True)
        if extra is not False and (not s.get("properties") or rng.random() < 0.2):
            for _ in range(rng.randrange(4)):
                out[rng.choice("pqrstuv")] = value(
                    extra if isinstance(extra, dict) else {}, rng, depth + 1
                )
        elif rng.random() < 0.02:
            out["zz"] = 1
        return out
    if t == "array":
        n = max(0, s.get("minItems", 0) + rng.randrange(-1, 3))
        return [value(s.get("items") or {}, rng, depth + 1) for _ in range(min(n, 6))]
    if t in ("integer", "number"):
        low, high = (
            s.get("minimum", s.get("exclusiveMinimum", -3)),
            s.get("maximum", s.get("exclusiveMaximum")),
        )
        x = rng.choice([low, low - 1, low + 1, high if high is not None else low + 7, (high if high is not None else low) + 1])  # fmt: skip
        return x if t == "integer" else rng.choice([x, x + 0.5])
    return {"string": rng.choice(WORDS), "boolean": rng.random() < 0.5, "null": None}[t]


def schema(rng, depth=0):
    """Random schemas, harsher than ours: nested unions, free keys, optional fields that may be null."""
    r = rng.random()
    if depth and (r < 0.45 or depth > 3):
        return rng.choice([
            {"type": "string", "minLength": 1, "maxLength": 5}, {"type": "string", "pattern": "^[a-z]"}, {"type": "integer", "minimum": 0, "maximum": 4},
            {"type": "number", "exclusiveMinimum": 0, "multipleOf": 0.5}, {"type": ["string", "null"]}, {"type": "boolean", "const": True}, {"enum": ["a", 1, None]},
            {"const": "a"}, {"type": "string", "format": "uri"}, {}, {"type": "object"}, {"type": "array"},
        ])  # fmt: skip
    if depth and r < 0.6:
        return {rng.choice(["anyOf", "oneOf"]): [schema(rng, depth + 1) for _ in range(2)]}
    if depth and r < 0.75:
        return {"type": "array", "items": schema(rng, depth + 1), "minItems": rng.randrange(3), "uniqueItems": rng.random() < 0.5}  # fmt: skip
    if depth and r < 0.85:
        return {
            "type": "object",
            "additionalProperties": schema(rng, depth + 1),
            "minProperties": 1,
        }
    names = rng.sample("abcdef", rng.randrange(1, 4))
    return {"type": "object", "properties": {n: schema(rng, depth + 1) for n in names}, "required": [n for n in names if rng.random() < 0.6], "additionalProperties": rng.random() < 0.2}  # fmt: skip


def bare(v):
    """Without the null fields: an optional null and an absent field are sent the same way."""
    if isinstance(v, dict):
        return {k: bare(x) for k, x in v.items() if x is not None}
    return [bare(x) for x in v] if isinstance(v, list) else v


def judge(tools, rng, official):
    from jsonschema import Draft202012Validator as V

    out = {"tools": len(tools), "values": 0, "right_values": 0, "disagreements": 0, "lost_values": 0, "changed_values": 0, "official_checker_refuses": 0, "own_rules_refuse": 0}  # fmt: skip
    first = []
    for t in P.run({"tools": tools})["tools"]:
        assert t["portable"], t
        whole = next(x["schema"] for x in tools if x["name"] == t["name"])
        V.check_schema(t["schema"])
        old, new, whole = V(whole), V(t["schema"]), P.original(whole)
        out["official_checker_refuses"] += bool(official(t["schema"]))
        left = P.inspect(t["schema"])
        out["own_rules_refuse"] += any(left[p][o] for p in left for o in left[p])
        for _ in range(VALUES):
            v = value(whole, rng)
            truth = old.is_valid(v)
            try:
                sent = P.send(v, whole)
                back = P.receive(sent, whole)
                said = new.is_valid(sent) and not P.errors(back, whole)
                out["changed_values"] += said and not P.same(bare(back), bare(v))
            except (ValueError, TypeError, KeyError, AttributeError):
                said = False
            out["values"] += 1
            out["right_values"] += truth
            out["disagreements"] += said != truth
            out["lost_values"] += truth and not said
            if said != truth and len(first) < 6:
                first.append({"schema": whole, "value": v, "truth": truth, "new": t["schema"]})
    return out, first


def main():
    from ais_client import mcp

    official, rng = lint(), random.Random(SEED)
    ours = [{"name": n, "schema": t[1]} for n, t in mcp.TOOLS.items()]
    harsh = [{"name": f"random {i}", "schema": schema(rng)} for i in range(400)]
    before = P.run({"tools": ours})["summary"]
    a, wrong = judge(ours, rng, official)
    b, wrong2 = judge(harsh, rng, official)
    theirs = [{"name": n, "schema": t} for n, t in json.loads((HERE / "data/github-mcp-tools.json").read_text("utf-8"))["tools"].items()]  # fmt: skip
    seen = P.run({"tools": theirs})
    refused = [t["name"] for t in seen["tools"] if not t["portable"]]
    c, wrong3 = judge(
        [t for t in theirs if t["name"] not in refused], random.Random(SEED + 4), official
    )
    for w in (wrong3 + wrong + wrong2)[:6]:
        print(json.dumps(w)[:900], file=sys.stderr)
    clean = lambda r: not r["official_checker_refuses"] and not r["own_rules_refuse"]
    save("s6_portable", {
        "data": "real", "source": "MCP tools of AIS; rules read in three official documentations on 2026-12-24", "before": before,
        "by_provider": {n: {"accepted": before["accepted_as_is"][p] / len(ours), "rule_ignored": before["with_a_rule_ignored_in_silence"][p] / len(ours)} for p, n in (("claude", "Claude"), ("openai", "GPT"), ("gemini", "Gemini"))},
        "official_checker_refuses_before": sum(bool(official(t["schema"])) for t in ours),
        "after": {"tools of AIS": a, "random schemas": b, "tools of GitHub": c},
        "before_github": seen["summary"], "github_refused_by_the_engine": refused, "github_refused_by_the_official_checker_before": sum(bool(official(t["schema"])) for t in theirs),
        "G1": {"share": round(before["accepted_everywhere_as_is"] / len(ours), 4), "holds": before["accepted_everywhere_as_is"] < len(ours) / 2},
        "G4": {"holds": clean(c) and not refused and c["disagreements"] == c["changed_values"] == 0},
        "G2": {"holds": clean(a)}, "G3": {"holds": a["disagreements"] == a["changed_values"] == 0},
    })  # fmt: skip


if __name__ == "__main__":
    main()
