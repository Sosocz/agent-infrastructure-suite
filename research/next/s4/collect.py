"""Collects real answers of a local model for s4/PROTOCOLE.md. One file per model and experiment, raw outputs kept.

python s4/collect.py <name of the model> <experiment>
Any server that speaks the common "chat completions" format on 127.0.0.1:8091 will do: nothing here is tied to a model
family. Every answer carries its tokens in and out, and `cut` when the limit stopped it.
"""

import json
import random
import re
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "s2")]
URL, SEED, SLOTS = "http://127.0.0.1:8091/v1/chat/completions", 4042026, 8


def ask(text, limit=400, temperature=0.0, seed=0, before=()):
    messages = [*before, {"role": "user", "content": text}]
    body = {"messages": messages, "max_tokens": limit, "temperature": temperature, "seed": seed, "chat_template_kwargs": {"enable_thinking": False}}  # fmt: skip
    call = urllib.request.Request(URL, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(call, timeout=600) as r:
        got = json.load(r)
    choice, usage = got["choices"][0], got["usage"]
    return {"text": choice["message"]["content"] or "", "in": usage["prompt_tokens"], "out": usage["completion_tokens"], "cut": choice["finish_reason"] == "length"}  # fmt: skip


def write(name, value):
    text = json.dumps(value, ensure_ascii=False) + "\n"
    (ROOT / "data" / f"{name}.json").write_text(text, encoding="utf-8", newline="\n")


def each(function, jobs):
    start = time.time()
    with ThreadPoolExecutor(SLOTS) as pool:
        rows = list(pool.map(function, jobs))
    print(sys.argv[1:], len(rows), "jobs", round(time.time() - start), "s", flush=True)
    return rows


# ---------------------------------------------------------------- T1: the same memories, another reader
def reader(model):
    import importlib.util

    spec = importlib.util.spec_from_file_location("s3_collect", ROOT / "s3" / "collect_model.py")
    s3 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(s3)
    s3.write = lambda name, rows: write(f"s4-reader-{model}", rows)
    s3.ThreadPoolExecutor = lambda _: ThreadPoolExecutor(SLOTS)
    s3.credit(1200, "credit")


# ---------------------------------------------------------------- R1: a second look, or more answers, for the same tokens
VOTES, TASKS = 5, 130


def last_value(text):
    """What follows the last "Answer:", without decoration."""
    found = re.findall(r"answer\s*:?\**\s*:?\s*(.+)", text, re.IGNORECASE)
    return re.sub(r"\s+", "", found[-1].strip().strip("`*. ")).replace('"', "'") if found else None


def review(model):
    tasks = json.loads((ROOT / "data/code-tasks.json").read_text("utf-8"))[:TASKS]

    def one(t):
        text = f"```python\n{t['code']}\n```\nWhat does `{t['call']}` return? Work it out step by step, briefly. Finish with one line: Answer: <the exact Python value>"
        got = [ask(text, 1200, 0.7, SEED + s) for s in range(VOTES)]
        first = [{"role": "user", "content": text}, {"role": "assistant", "content": got[0]["text"]}]
        again = ask("Check your answer again. Keep it if it is right, correct it if it is wrong. Finish with one line: Answer: <the exact Python value>", 1200, 0.7, SEED + 99, first)
        row = lambda g: {"said": last_value(g["text"]), "in": g["in"], "out": g["out"], "cut": g["cut"]}
        return {"id": t["id"], "truth": re.sub(r"\s+", "", t["answer"]).replace('"', "'"), "votes": [row(g) for g in got], "again": row(again), "sample": got[0]["text"][-200:]}

    write(f"s4-review-{model}", each(one, tasks))


if __name__ == "__main__":
    globals()[sys.argv[2]](sys.argv[1])
