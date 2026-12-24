"""Reads the public data of S4 and keeps only what is needed. Run once, with s4/requirements.txt.

uv run --no-project --python 3.12 --with-requirements s4/requirements.txt python s4/fetch.py
"""

import json
import random
from pathlib import Path

import duckdb

DATA, HUB = Path(__file__).resolve().parents[1] / "data", "https://huggingface.co/datasets/"
db = duckdb.connect()
db.execute("INSTALL httpfs; LOAD httpfs")


def write(name, value):
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n"
    (DATA / f"{name}.json").write_text(text, encoding="utf-8", newline="\n")
    print(name, len(text))


files = [
    f"{HUB}yoonholee/terminalbench-trajectories/resolve/main/data/train-0000{i}-of-00002.parquet"
    for i in (0, 1)
]
runs = {}
query = "select agent, model, task_name, reward, cost_cents from read_parquet($1) order by agent, model, task_name, started_at, trial_id"
for agent, model, task, reward, cost in db.execute(query, [files]).fetchall():
    cell = runs.setdefault(f"{agent} | {model}", {}).setdefault(task, [])
    cell.append([int(reward), round(cost, 3) if cost and cost > 0 else None])
write(
    "terminal-bench",
    {"source": HUB + "yoonholee/terminalbench-trajectories", "license": "Apache-2.0", "runs": runs},
)

for name, url, label, licence in (
    (
        "banking77",
        "PolyAI/banking77/resolve/main/data/train-00000-of-00001.parquet",
        "label",
        "CC-BY-4.0",
    ),
    (
        "clinc150",
        "clinc/clinc_oos/resolve/main/plus/train-00000-of-00001.parquet",
        "intent",
        "CC-BY-3.0",
    ),
):
    rows = db.execute(
        f"select text, {label} from read_parquet($1) order by all", [HUB + url]
    ).fetchall()
    by = {}
    for text, y in rows:
        by.setdefault(y, []).append(text.strip())
    kept = {
        y: random.Random(f"4042026{name}{y}").sample(t, min(90, len(t)))
        for y, t in by.items()
        if len(t) >= 90
    }
    write(name, {"source": HUB + url.split("/resolve")[0], "license": licence, "texts": kept})

# MASSIVE, English: Amazon, CC-BY-4.0 (the copy read here, by MTEB, is packaged under Apache-2.0)
url = "mteb/amazon_massive_intent/resolve/main/train/en.json.gz"
by = {}
for text, y in db.execute(
    "select text, label from read_json_auto($1) order by all", [HUB + url]
).fetchall():
    by.setdefault(y, []).append(text.strip())
kept = {y: random.Random(f"4042026massive{y}").sample(t, 90) for y, t in by.items() if len(t) >= 90}
write(
    "massive",
    {
        "source": "https://huggingface.co/datasets/AmazonScience/massive",
        "license": "CC-BY-4.0",
        "texts": kept,
    },
)

# CRUXEval (Gu and others 2024): code and data under MIT. What does a short function return?
rows = db.execute("select id, code, input, output from read_json_auto($1) order by id", [HUB + "cruxeval-org/cruxeval/resolve/main/test.jsonl"]).fetchall()  # fmt: skip
rows = [r for r in rows if len(r[1]) + len(r[2]) <= 900]
write("cruxeval", {"source": HUB + "cruxeval-org/cruxeval", "license": "MIT", "tasks": [
    {"id": f"{i.split('_')[1]}.0", "code": c, "call": f"f({x})", "answer": y} for i, c, x, y in random.Random("4042026crux").sample(rows, 200)]})  # fmt: skip

# GSM8K (Cobbe and others 2021): MIT. School problems in words, one number to find.
rows = db.execute("select question, answer from read_parquet($1) order by question", [HUB + "openai/gsm8k/resolve/main/main/test-00000-of-00001.parquet"]).fetchall()  # fmt: skip
write("gsm8k", {"source": HUB + "openai/gsm8k", "license": "MIT", "tasks": [
    {"id": f"{n}.0", "question": q, "answer": a.split("####")[1].strip().replace(",", "")} for n, (q, a) in enumerate(random.Random("4042026gsm").sample(rows, 200))]})  # fmt: skip
