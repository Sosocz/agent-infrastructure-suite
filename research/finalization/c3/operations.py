"""Paired local work on two existing archives. Defects and missing labels are fixtures."""

import json
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from hashlib import sha256
from itertools import combinations, product
from math import comb
from pathlib import Path
from statistics import median
from zipfile import ZipFile

from backend.engines import audit, coverage, independence, topology

base = Path(__file__).resolve().parents[1]
rng = random.Random(7216)
pins = {}
for p in sorted((base / "local").glob("*.zip")):
    with ZipFile(p) as z:
        records = z.read("SHA256SUMS").decode().splitlines()
        assert len(records) == len(z.namelist()) - 1 == len(set(z.namelist())) - 1
        for line in records:
            digest, name = line.split("  ", 1)
            assert sha256(z.read(name)).hexdigest() == digest
            pins[(p.name, name)] = digest
assert len(pins) == 137
rows = []


def compare(kind, trial, methods, **details):
    order = list(methods)
    rng.shuffle(order)
    record = {"product": kind, "trial": trial, "order": order, **details}
    for arm in order:
        start = time.perf_counter_ns()
        record[arm] = methods[arm]()
        record[arm]["ns"] = time.perf_counter_ns() - start
    rows.append(record)


def verification(i):
    group = rng.sample(list(pins), 8)

    def inspect(use_ais=False):
        seen = []
        expected = {str(j): pins[k] for j, k in enumerate(group)}
        for j, (archive, name) in enumerate(group):
            with ZipFile(base / "local" / archive) as z:
                data = z.read(name)
            if j == 0 and i % 2:
                data += b"test"
            seen.append({"item": str(j), "status": "success", "sha256": sha256(data).hexdigest()})
        ok = {item["item"]: item["sha256"] for item in seen} == expected
        if use_ais:
            state = coverage.coverage(
                dict.fromkeys(expected, 1), [("observer", seen)], critical=["0"]
            )
            ok = ok and not state["missing"]
        return {"accept": ok}

    compare(
        "verify",
        i,
        {"classic": inspect, "ais": lambda: inspect(True)},
        expected=i % 2 == 0,
        group=group,
    )


def inspection(i):
    nbad = [0, 9, 10, 11, 18][i % 5]
    group = list(pins)[:100]
    order = rng.sample(group, 100)
    grouped = bool(i % 2)
    bad = set(group[:nbad] if grouped else rng.sample(group, nbad))
    stop = next(
        n
        for n in range(3, 101)
        if 20 * sum(comb(11, j) * comb(89, n - j) for j in range(3)) <= comb(100, n)
    )

    def inspect(use_ais=False):
        k = 0
        for n, key in enumerate(order, 1):
            with ZipFile(base / "local" / key[0]) as z:
                data = z.read(key[1])
            k += sha256(data + (b"x" if key in bad else b"")).hexdigest() != pins[key]
            if use_ais:
                state = audit.ppr_certifies(100, 10, Fraction(1, 20), n, k)
                if state != "continue":
                    return {"reads": n, "accept": state != "refuted"}
            elif n == stop and k <= 2:
                return {"reads": n, "accept": True}
        return {"reads": 100, "accept": k <= 10}

    compare(
        "audit",
        i,
        {"classic": inspect, "ais": lambda: inspect(True)},
        expected=nbad <= 10,
        defects=nbad,
        grouped=grouped,
        order_sha=sha256(str(order).encode()).hexdigest(),
    )


def provenance(i):
    # Source identity = local document name. Full profile adds the one shared runner.
    group = {str(n): set(samples[n]["docs"]) for n in rng.sample(range(12), 6)}
    if i % 2:
        for v in group.values():
            v.add("index_runner")
    unknown = sorted(group)[: i % 3]
    for k in unknown:
        group[k] = None
    known = [k for k in group if group[k]]
    maximum = max(
        len(s)
        for j in range(len(known) + 1)
        for s in combinations(known, j)
        if sum(len(group[k]) for k in s) == len(set().union(*(group[k] for k in s)))
    )

    def classic():
        used = set()
        count = 0
        for k in sorted(known, key=lambda x: (len(group[x]), x)):
            if not used.intersection(group[k]):
                count += 1
                used.update(group[k])
        return {"count": count}

    def ais():
        r = independence.disjoint(group)
        assert r["unknown"] == unknown and r["lower"] == r["upper"] == maximum
        return {"count": r["lower"]}

    compare(
        "independence",
        i,
        {"classic": classic, "ais": ais},
        expected=maximum,
        traces={k: sorted(v) if v else None for k, v in group.items()},
    )


def verify_file(key, agent):
    start = time.perf_counter_ns()
    with ZipFile(base / "local" / key[0]) as z, z.open(key[1]) as f:
        h = sha256()
        if agent == "stream":
            for block in iter(lambda: f.read(4096), b""):
                h.update(block)
        else:
            h.update(f.read())
        assert h.hexdigest() == pins[key]
    return (time.perf_counter_ns() - start + 999) // 1000


def planning(i, pool):
    agents = ("stream", "whole")
    keys = {str(n): k for n, k in enumerate(rng.sample(list(pins), 4))}
    train = {
        name: {a: [verify_file(k, a) for _ in range(5)] for a in agents} for name, k in keys.items()
    }
    tasks = {
        name: {
            "parents": [],
            "options": {a: {"cost": median(v), "duration": median(v)} for a, v in m.items()},
        }
        for name, m in train.items()
    }
    # Cost = occupied worker microseconds. No financial or CPU interpretation.
    _, budget, deadline = topology.earliest_finish(tasks)

    def objective(choice):
        loads = [
            sum(tasks[n]["options"][a]["cost"] for n, b in zip(keys, choice, strict=True) if b == a)
            for a in agents
        ]
        return sum(loads), max(loads)

    target = min(
        (cost, end)
        for cost, end in map(objective, product(agents, repeat=4))
        if cost <= budget and end <= deadline
    )

    def execute(use_ais=False):
        start = time.perf_counter_ns()
        if use_ais:
            result = topology.solve(tasks, deadline, budget)
            slots, cost, end = result["schedule"], result["total_cost"], result["makespan"]
            assert (cost, end) == target
        else:
            slots, cost, end, _ = topology.best_hint(tasks, deadline, budget)
        plan_ns = time.perf_counter_ns() - start

        def worker(a):
            return [
                verify_file(keys[k], a)
                for k in sorted(keys, key=lambda k: slots[k]["start"])
                if slots[k]["agent"] == a
            ]

        start = time.perf_counter_ns()
        runs = list(pool.map(worker, agents))
        assert sum(map(len, runs)) == len(keys)
        return {
            "predicted": [cost, end],
            "planning_ns": plan_ns,
            "execution_ns": time.perf_counter_ns() - start,
            "occupied_us": sum(map(sum, runs)),
            "schedule": slots,
        }

    compare(
        "topology",
        i,
        {"classic": execute, "ais": lambda: execute(True)},
        expected=target,
        train=train,
        files=keys,
        deadline_us=deadline,
        budget_us=budget,
    )


samples = [json.loads(line) for line in (base / "c3/paired.jsonl").read_text().splitlines()][:12]
with ThreadPoolExecutor(2) as pool:
    for i in range(20):
        verification(i)
        inspection(i)
        provenance(i)
        planning(i, pool)
with Path(__file__).with_name(sys.argv[1] + ".json").open("x") as f:
    json.dump(rows, f, indent=2)
