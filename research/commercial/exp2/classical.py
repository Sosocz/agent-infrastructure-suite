"""Run from the repository root with python -m research.commercial.exp2.classical."""
import hashlib
import json
import random
import re
import sqlite3
import statistics
import tempfile
import time
import zipfile
from pathlib import Path

from integrations.verify import criteria
from research.commercial.exp2.measure import OBSERVER, plan_v1

DIRECTORY = Path(__file__).parent
SQL = """
WITH ranked AS (
 SELECT *, ROW_NUMBER() OVER (PARTITION BY item ORDER BY day DESC, pos DESC) AS rank
 FROM purchases WHERE status = 'ok'
), kept AS (
 SELECT *, CASE currency WHEN 'USD' THEN (qty*unit_cents*:rate+500)/1000
 ELSE qty*unit_cents END AS cents FROM ranked WHERE rank=1
)
SELECT COALESCE(SUM(CASE WHEN category IN (:a,:b) THEN cents ELSE 0 END),0),
 COUNT(*), (SELECT item FROM kept ORDER BY cents DESC,item DESC LIMIT 1) FROM kept
"""


def oracle(task):
    a, b = re.search(r"whose category is '([a-z]+)' or '([a-z]+)'", task["question"]).groups()
    db = sqlite3.connect(":memory:")
    try:
        db.execute("CREATE TABLE purchases(pos, item, category, qty, unit_cents, currency, day, status)")
        db.executemany("INSERT INTO purchases VALUES (:pos,:item,:category,:qty,:unit_cents,:currency,:day,:status)",
                       [dict(row, pos=i) for i, row in enumerate(task["rows"])])
        result = db.execute(SQL, dict(a=a, b=b, rate=task["rate_permille"])).fetchone()
        return dict(zip(("total_eur_cents", "kept_count", "top_item"), result, strict=True))
    finally:
        db.close()


def classical(path, answer):
    actual = json.loads(path.read_bytes())
    return isinstance(actual, dict) and actual.keys() == answer.keys() and all(
        type(actual[k]) is type(v) and actual[k] == v for k, v in answer.items()
    )


def measure():
    archive = DIRECTORY / "recovered-inputs.zip"
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    if digest != "049c3eebfa95a847a63d2beb55bf647035a173ed73a2b8a4c46b857b53b7e313":
        raise ValueError("unexpected corpus")
    rng = random.Random(20261220)
    rows = []
    with zipfile.ZipFile(archive) as z, tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        truth = json.loads(z.read("private/truth.json"))
        for index in range(40):
            tid = f"t{index:02}"
            answer = oracle(json.loads(z.read(f"tasks/{tid}.json")))
            if answer != truth[tid]:
                raise ValueError(f"oracle disagreement {tid}")
            path = root / (tid + ".json")
            path.write_bytes(z.read(f"out/b{index//10}/{tid}.json"))
            plan = plan_v1(tid, answer)
            job = {"id": tid, "scope": {"observer": OBSERVER, "revision": "r1",
                   "rule_version": criteria.prepare(plan)["criterion_sha256"],
                   "data_version": criteria.digest(["ais.criteria.v1", "verify", OBSERVER, [tid], [tid]])}}
            for repeat in range(5):
                order = ["verify", "classical"]
                rng.shuffle(order)
                row = dict(task=tid, repeat=repeat, order=order)
                for method in order:
                    start = time.perf_counter_ns()
                    if method == "verify":
                        ok = criteria.evaluate(plan, job, root)["data"]["items"][0]["status"] == "success"
                    else:
                        ok = classical(path, answer)
                    row[method] = dict(ns=time.perf_counter_ns()-start, accept=ok)
                rows.append(row)
    return dict(corpus_sha256=digest, sql_oracles_matched=40, rows=rows,
                disagreements=sum(r["classical"]["accept"] != r["verify"]["accept"] for r in rows),
                median_ns={k: statistics.median(r[k]["ns"] for r in rows) for k in ("verify", "classical")})


if __name__ == "__main__":
    print(json.dumps(measure(), indent=1))
