"""Recompute descriptive results from disjoint cohorts. No network or database."""

import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from statistics import median
from xml.etree import ElementTree

root = Path(__file__).parent


def read(name):
    return (root / name).read_text("utf8")


def lines(name):
    return [json.loads(x) for x in read(name + ".jsonl").splitlines()]


pairs = lines("paired")
docs = [x for x in pairs if x["case"] == "docs"]
fixtures = [x for x in pairs if x["case"] != "docs"]
stops = lines("stops")
records = lines("races")
tasks = [x for x in records if "task" in x]
races = [x for x in records if "workers" in x]
assert len(docs) == 12 and len(fixtures) == 30 and len(stops) == 21
assert len(tasks) == 20 and len(races) == 20 and len(records) == 40
assert Counter(x["workers"] for x in races) == {2: 5, 8: 5, 16: 5, 32: 5}
assert Counter(x["exit"] for x in stops) == {51: 3, 52: 18}
for race in races:
    assert Counter(w[0] for w in race["results"]) == {"held": 1, "conflict": race["workers"] - 1}


def stats(values):
    return {"n": len(values), "sum": sum(values), "median": median(values), "max": max(values)}


def decisions(rows, arm):
    result = [(set(row[arm]["used"]), set(row["oracle"])) for row in rows]
    return {
        "exact": sum(a == b for a, b in result),
        "wrong": sum(len(a - b) for a, b in result),
        "missed": sum(len(b - a) for a, b in result),
        "consume_ms": stats([r[arm]["consume_ms"] for r in rows]),
    }


summary = {
    "local": {},
    "fixtures": {},
    "stops": {},
    "tasks": {},
    "races": {},
    "operations": {},
    "tests": {},
}
for arm in ("transfer", "classic"):
    summary["local"][arm] = {
        **decisions(docs, arm),
        "prompt": sum(x[arm]["prompt"] for x in docs),
        "completion": sum(x[arm]["completion"] for x in docs),
        "correct": sum(x[arm]["correct"] for x in docs),
        "pre_model_ms": stats([x[arm]["total_ms"] for x in docs]),
        "end_to_end_ms": stats(
            [x[arm]["total_ms"] + x[arm]["model_ms"] + x["runner_ms"] for x in docs]
        ),
    }
    summary["fixtures"][arm] = decisions(fixtures, arm)
for arm in ("transfer", "classic", "trace_classic"):
    summary["stops"][arm] = decisions(stops, arm)
for arm in ("sync", "registry", "coord"):
    values = [x[arm]["ms"] for x in tasks]
    summary["tasks"][arm] = {
        "timing_ms": stats(values),
        "tasks_s": 1000 * len(values) / sum(values),
        "delivered": sum(x[arm]["matches"] and x[arm]["ack"] for x in tasks),
        "duplicates": sum(x[arm]["duplicates"] for x in tasks),
    }
for n in [2, 8, 16, 32]:
    times = [x["elapsed_ms"] for x in races if x["workers"] == n]
    summary["races"][n] = {
        "timing_ms": stats(times),
        "attempts_s": n * len(times) * 1000 / sum(times),
    }
operations = json.loads(read("operations.json"))
for name, field in {
    "verify": "accept",
    "audit": "accept",
    "independence": "count",
    "topology": "predicted",
}.items():
    rows = [x for x in operations if x["product"] == name]
    assert len(rows) == 20
    summary["operations"][name] = {}
    for arm in ("ais", "classic"):
        row = {
            "exact": sum(x[arm][field] == x["expected"] for x in rows),
            "ms": stats([x[arm]["ns"] / 1e6 for x in rows]),
        }
        if name == "audit":
            row["reads"] = sum(x[arm]["reads"] for x in rows)
            row["false_accepts"] = [
                x["trial"] for x in rows if x[arm]["accept"] and not x["expected"]
            ]
        if name == "topology":
            row["missed_deadlines"] = sum(
                x[arm]["execution_ns"] > x["deadline_us"] * 1000 for x in rows
            )
            row["planning_ms"] = stats([x[arm]["planning_ns"] / 1e6 for x in rows])
        summary["operations"][name][arm] = row
for xml in sorted(root.glob("*.xml")):
    suite = next(ElementTree.parse(xml).iter("testsuite"))
    if xml.name.endswith("red.xml"):
        continue
    assert all(int(suite.get(key)) == 0 for key in ["errors", "failures", "skipped"])
    summary["tests"][xml.name] = int(suite.get("tests"))
for label, metadata in json.loads(read("archives.json")).items():
    assert sha256(Path(label).read_bytes()).hexdigest() == metadata["sha256"]
print(json.dumps(summary, indent=2))
