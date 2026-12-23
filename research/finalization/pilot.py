"""Paired synthetic decisions. Run after Alembic migrations on a dedicated local test DB."""

import argparse
import json
import os
import time
from fractions import Fraction
from hashlib import sha256
from itertools import combinations
from math import comb
from pathlib import Path
from random import Random
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy.engine import make_url

from backend.core import Context, engine, issue
from backend.engines import audit, coverage, independence, topology, transfers
from backend.modules import sync
from tests.independent.test_topology import exhaustive

parser = argparse.ArgumentParser()
parser.add_argument("--run", choices=["pairs", "review-pairs"], default="pairs")
args = parser.parse_args()
url = make_url(os.environ["DATABASE_URL"])
assert url.host == "127.0.0.1" and url.database.endswith("_test")
rng = Random(7216)
rows = []


def pair(name, index, ais, baseline, oracle):
    order = ["ais", "baseline"]
    rng.shuffle(order)
    record = {"product": name, "case": index, "order": order, "oracle": oracle}
    for method in order:
        start = time.perf_counter_ns()
        value, work = (ais if method == "ais" else baseline)()
        elapsed = time.perf_counter_ns() - start
        record[method] = {"value": value, "work": work, "ns": elapsed, "match": value == oracle}
    rows.append(record)


def verify(i):
    hashes = {str(k): sha256(str(k).encode()).hexdigest() for k in range(12)}
    observed = [{"item": k, "status": "success", "sha256": v} for k, v in hashes.items()]
    if i % 5 == 1:
        observed.pop()
    elif i % 5 == 2:
        observed.append(observed[0] | {"sha256": "0" * 64})
    elif i % 5 == 3:
        observed.append(observed[0])
    elif i % 5 == 4:
        observed[1] = observed[1] | {"sha256": "1" * 64}

    def baseline():
        found = {r["item"]: r["sha256"] for r in observed}
        return found == hashes and all(found[r["item"]] == r["sha256"] for r in observed), len(
            observed
        )

    def ais():
        result = coverage.coverage(
            dict.fromkeys(hashes, 1), [("observer", observed)], critical=["0"]
        )
        return not result["missing"] and all(
            hashes[r["item"]] == r["sha256"] for r in observed
        ), len(observed)

    pair("verify", i, ais, baseline, i % 5 in (0, 3))


def batch(i):
    defects = [0, 9, 10, 11, 18][i % 5]
    items = list(range(100))
    rng.shuffle(items)
    actual = set(range(defects)) if i % 2 else set(rng.sample(items, defects))
    sequence = [k in actual for k in items]
    limit = Fraction(1, 20)

    def baseline():
        # One precommitted look, accepting up to two observed defects.
        n = next(
            n
            for n in range(3, 101)
            if 20 * sum(comb(11, j) * comb(89, n - j) for j in range(3)) <= comb(100, n)
        )
        if sum(sequence[:n]) <= 2:
            return True, n
        return sum(sequence) <= 10, 100

    def ais():
        count = 0
        for n, bad in enumerate(sequence, 1):
            count += bad
            status = audit.ppr_certifies(100, 10, limit, n, count)
            if status != "continue":
                return status != "refuted", n
        raise AssertionError

    pair("audit", i, ais, baseline, defects <= 10)


def transfer(i):
    graph = {str(k): [str(k - 1)] if k % 4 else [] for k in range(16)}
    visible = graph.copy()
    if i % 5 == 0:
        visible["1"] = []
    previous = {k: sha256(k.encode()).hexdigest() for k in graph}
    current = previous.copy()
    allowed = set(graph)
    changed = "0" if i % 5 == 0 else rng.choice(list(graph))
    if i % 2:
        allowed.remove(changed)
    else:
        current[changed] = sha256(b"changed").hexdigest()
    oracle = sorted(k for k in graph if int(k) // 4 != int(changed) // 4 or int(k) < int(changed))

    def baseline():
        keep = set()
        for k, parents in visible.items():
            if k in allowed and previous[k] == current[k] and keep.issuperset(parents):
                keep.add(k)
        return sorted(keep), len(graph) - len(keep)

    def ais():
        keep = transfers.revalidate(visible, list(graph), previous, current, allowed)["reusable"]
        return keep, len(graph) - len(keep)

    pair("transfer", i, ais, baseline, oracle)


def packing(i):
    sources = {str(k): set(rng.sample("abcdefgh", rng.randint(1, 3))) for k in range(8)}
    exact = max(
        n
        for n in range(9)
        if any(
            all(not x & y for x, y in combinations(group, 2))
            for group in combinations(sources.values(), n)
        )
    )

    def baseline():
        used = set()
        count = 0
        for group in sorted(sources.values(), key=len):
            if not used & group:
                used.update(group)
                count += 1
        return count, None

    pair(
        "independence", i, lambda: (independence.disjoint(sources)["lower"], None), baseline, exact
    )


def planning(i):
    tasks = {
        str(k): {
            "parents": ["0"] if k == 3 else [],
            "options": {
                a: {"duration": rng.randint(1, 5), "cost": rng.randint(1, 9)} for a in "ab"
            },
        }
        for k in range(4)
    }
    deadline = (1, 5, 8, 12, 16)[i % 5]
    exact = exhaustive(tasks, deadline, 26)

    def baseline():
        plan = topology.best_hint(tasks, deadline, 26)
        return (plan[1:3] if plan else None), "feasible" if plan else "unknown"

    def ais():
        plan = topology.solve(tasks, deadline, 26)
        value = (plan["total_cost"], plan["makespan"]) if plan["schedule"] else None
        return value, plan["status"]

    pair("topology", i, ais, baseline, exact)


org = uuid4().hex
source = issue(org, "agent", ["sync"])[0]
workspace = uuid4().hex


def leases(i):
    name = "fixture" + str(i)
    expected = 1 if i % 2 else 2

    def baseline():
        with engine.begin() as conn:
            ctx = Context(conn, org, source, "agent", ["sync"])
            ctx.sql("SELECT set_config('suite.org',:org,true)")
            ctx.sql(
                """INSERT INTO resources(org,kind,id,body) VALUES (:org,'pilot_registry',:id,
                       jsonb_build_object('owner',cast(:source as text),'epoch',1,
                       'until_at',clock_timestamp()+interval '60 seconds'))""",
                id=name,
            )
        with engine.begin() as conn:
            ctx = Context(conn, org, source, "agent", ["sync"])
            ctx.sql("SELECT set_config('suite.org',:org,true)")
            row = ctx.sql(
                """UPDATE resources SET body=body || jsonb_build_object('epoch',2,
                      'until_at',clock_timestamp()+interval '60 seconds'), version=version+1
                      WHERE org=:org AND kind='pilot_registry' AND id=:id AND body->>'owner'=:source
                      AND (body->>'epoch')::int=:expected AND (body->>'until_at')::timestamptz>clock_timestamp()""",
                id=name,
                expected=expected,
            )
            return row.rowcount == 1, 2

    def ais():
        for epochs in (None, {name: expected}):
            try:
                with engine.begin() as conn:
                    ctx = Context(conn, org, source, "agent", ["sync"])
                    ctx.sql("SELECT set_config('suite.org',:org,true)")
                    sync.reserve(
                        ctx,
                        sync.Reserve(
                            op="reserve",
                            workspace=workspace,
                            request_id=uuid4().hex,
                            resources=[name],
                            lease_seconds=60,
                            epochs=epochs,
                        ),
                    )
            except HTTPException as error:
                assert error.status_code == 409 and epochs
                return False, 2
        return True, 2

    pair("sync", i, ais, baseline, expected == 1)


for i in range(50):
    verify(i)
    if i < 20:
        for scenario in (batch, transfer, packing, planning, leases):
            scenario(i)
with Path(__file__).with_name(args.run + ".json").open("x") as file:
    json.dump(rows, file, indent=2)
