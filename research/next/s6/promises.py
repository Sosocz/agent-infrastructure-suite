"""Test K of s6/PROTOCOLE.md: the same settings, sent to several servers, each with a control that has no rule.

python s6/promises.py <llama.cpp|ollama|vllm> <url> <model> <version> [name of the file]
"""

import copy
import json
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "s6")]
from settings import CASES, NOT_PROMISED, STORY, TOOLS, say

TIMES = 8
QUIET = {  # how each server is told not to think aloud
    "llama.cpp": {"chat_template_kwargs": {"enable_thinking": False}},
    "vllm": {"chat_template_kwargs": {"enable_thinking": False}},
    "ollama": {"reasoning_effort": "none"},
}


def strict(tool, rule):
    tool = copy.deepcopy(tool)
    tool["function"] |= {"strict": True}
    tool["function"]["parameters"] = {"type": "object", "properties": {"city": rule}, "required": ["city"], "additionalProperties": False}  # fmt: skip
    return tool


ASK = "What is the weather in Paris? Use the tool."
EXTRA = {
    "strict tool arguments": say(ASK, tools=[strict(TOOLS[0], {"type": "string", "enum": ["Rome", "Oslo"]})]),
    "tool_choice allowed_tools": say(ASK, tools=TOOLS, tool_choice={"type": "allowed_tools", "allowed_tools": {"mode": "required", "tools": [{"type": "function", "function": {"name": "population"}}]}}),
}  # fmt: skip


def without(name, body):
    """The same request, without the rule under test."""
    body = copy.deepcopy(body)
    if name.startswith("schema "):
        rule = body["response_format"]["json_schema"]["schema"]["properties"]["x"]
        keep = {"type", "items", "additionalProperties"}
        for k in set(rule) - keep:
            del rule[k]
    elif name == "strict tool arguments":
        body["tools"] = [strict(TOOLS[0], {"type": "string"})]
    else:
        for k in ("max_completion_tokens", "stop", "n", "logprobs", "top_logprobs", "response_format", "tool_choice", "parallel_tool_calls"):  # fmt: skip
            body.pop(k, None)
        if name.startswith("max_"):
            body.pop("max_tokens", None)
    return body


def trim(r):
    """What the checks read, without the bulk."""
    if "choices" not in r:
        return r
    out = {"choices": [], "usage": r.get("usage")}
    for c in r["choices"]:
        m = c.get("message") or {}
        one = {"finish_reason": c.get("finish_reason"), "message": {k: m[k] for k in ("content", "tool_calls", "refusal") if m.get(k) is not None}}  # fmt: skip
        if c.get("logprobs"):
            one["logprobs"] = {"content": (c["logprobs"].get("content") or [])[:1]}
        out["choices"].append(one)
    return out


def main():
    server, url, model, version = sys.argv[1:5]
    label = sys.argv[5] if len(sys.argv) > 5 else server

    def post(body):
        data = {"model": model, "max_tokens": 200, "temperature": 0.8} | QUIET[server] | body
        sent = json.dumps({k: v for k, v in data.items() if v is not None}).encode()
        r = urllib.request.Request(url, sent, {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(r, timeout=300) as f:
                return {"http": 200, "answer": trim(json.load(f))}
        except urllib.error.HTTPError as e:
            return {"http": e.code, "answer": e.read().decode("utf-8", "replace")[:300]}

    bodies = {n: b for n, (b, _) in CASES.items()} | EXTRA
    jobs = [(n, arm, b | {"seed": i}) for n, body in bodies.items() for arm, b in (("rule", body), ("control", without(n, body))) for i in range(TIMES)]  # fmt: skip
    jobs += [("made_up_setting", "rule", say("Say yes.", made_up_setting=3, seed=1))]
    start = time.time()
    post(say("Say yes."))
    with ThreadPoolExecutor(8) as pool:
        got = list(pool.map(lambda j: post(j[2]), jobs))
    rows = [{"setting": n, "arm": a, "request": b} | g for (n, a, b), g in zip(jobs, got, strict=True)]  # fmt: skip
    for i in range(4):  # alone, one after the other
        body = say(STORY, temperature=1.0, seed=7)
        rows.append({"setting": "seed, asked one at a time", "arm": "rule", "request": body} | post(body))  # fmt: skip
    out = {"server": server, "version": version, "model": model, "seconds": round(time.time() - start), "not_promised_by_openai": sorted(NOT_PROMISED), "rows": rows}  # fmt: skip
    (ROOT / f"data/s6-promises-{label}.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")  # fmt: skip
    print(server, len(rows), "answers", out["seconds"], "s", {c: sum(r["http"] == c for r in rows) for c in {r["http"] for r in rows}})  # fmt: skip


if __name__ == "__main__":
    main()
