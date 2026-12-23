"""Delay of attention requests: strict priority against fair queueing, with a proved bound.

Model. Priorities p have weights w_p = p + 1. A token bucket of B cost units refills at B/I per
second, and the recipient drains at least every G seconds. C is the largest request cost and
n the number of priorities in use. Virtual time v is the start tag of the last request served.
The first waiting request of p starts at S = max(v, F_p), where F_p = S + c/w_p is the finish tag
of the previous one. The smallest S is served, and an unaffordable one stops the drain.

Theorem. Let x, of priority p and cost c, arrive behind A units of its own priority, and let
W = sum of the weights in use. If G <= I(1 - C/B), x is delivered, unless its deadline passes,
within  D = N I/B + G,  with  N = (A + C)(W - w_p)/w_p + (n - 1)C + A + c.
D depends on the other priorities only through their weights, never through their load.

Proof. Tags served never decrease. When x arrives, the last request of p was served at a tag
at most v, so S_x <= v + (C + A)/w_p. Whatever is served before x has a tag in [v, S_x]. For another
priority q, successive tags differ by at least c_k/w_q, so its costs sum to at most
w_q(S_x - v) + C. Adding all q, then the A units ahead and x itself, at most N units are served up to
and including x. A drain stops with less than C in the bucket, or with nothing waiting, so with
the condition on G no token is lost while x waits, except those of a bucket already full at the
first drain, which then holds more than the refill since the arrival. At the first drain after N I/B
seconds, the tokens cover every request up to x. Rounding adds at most one microsecond per drain. QED
(The argument is that of Goyal, Vin and Cheng for start-time fair queueing, with a bucket for link.)

Protocol, fixed before the first run. B = 20, I = 1 h, drain every minute, costs 1 to 4,
deadlines 24 h, 48 h simulated, five seeds. The simulation calls the functions of the service.
`aging` is the simplest alternative without starvation: arrival order, one priority level being
worth one hour, on the same bucket.
- H1: with priority 9 at 1.5 times the capacity, strict delivers under 5 % of priority 0 before the
  deadline and fair delivers all of it.
- H2: no request waits longer than D, there and in 300 random workloads.
- H3: at 80 % load spread over ten priorities, the p95 wait of priority 9 is at most twice as long
  with fair as with strict.
- H4: within one minute, strict can deliver two budgets across a window boundary, and fair at
  most 1 + 1/60 budget.
- H5: when the load of priority 9 goes from 1.5 to 4.5 times the capacity, the longest wait of
  priority 0 more than doubles with aging and grows by less than 25 % with fair.
- H6: over HTTP, the median drain of eight requests takes at most 10 % longer with fair.

Run: PYTHONPATH=".;sdk/python" TEST_DATABASE_URL=... python -m research.program.attention_t98 [out]
"""

import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from random import Random
from statistics import median
from time import perf_counter, process_time
from uuid import uuid4

BUDGET, INTERVAL, GAP, HOURS, DAY = 20, 3600, 60, 48, 86400
ORIGIN = datetime(2026, 1, 1, tzinfo=UTC)
AGE = 3600


def bound(priority, ahead, largest, cost, budget, interval, gap, weights):
    """Seconds, for a request finding `ahead` units of its own priority."""
    own = weights[priority]
    units = (
        (ahead + largest) * (sum(weights.values()) - own) / own
        + (len(weights) - 1) * largest
        + ahead
        + cost
    )
    return units * interval / budget + gap


def policy(name, budget=BUDGET, interval=INTERVAL):
    common = {"budget": budget, "interval_seconds": interval, "discipline": name}
    if name == "strict":
        return common | {"spent": 0, "window_start": ORIGIN.isoformat()}
    return common | {"full_us": 0, "lag": {}}


def aging(state, queue, clock):
    """Arrival order with a head start of one hour per priority level, on the same bucket."""
    from backend.modules import attention

    def key(row):
        return row["created_at"] - timedelta(seconds=AGE * row["body"]["request"]["priority"])

    ordered, chosen = sorted(queue, key=lambda r: (key(r), r["id"])), []
    for row in ordered:  # one class at a time: fair() then only applies the bucket
        taken, _ = attention.fair(state, [row], clock)
        state["lag"] = {}
        if not taken:
            break
        chosen += taken
    return chosen, None


def simulate(name, arrivals, budget=BUDGET, interval=INTERVAL, gap=GAP, hours=HOURS):
    """arrivals: sorted (second, priority, cost, deadline). Returns one record per request."""
    from backend.modules import attention

    choose = {"strict": attention.strict, "fair": attention.fair, "aging": aging}[name]
    state, waiting, records, position = policy(name, budget, interval), {}, [], 0
    for tick in range(gap, hours * 3600 + gap, gap):
        while position < len(arrivals) and arrivals[position][0] <= tick:
            second, priority, cost, deadline = arrivals[position]
            ahead = sum(
                r["body"]["request"]["cost"]
                for r in waiting.values()
                if r["body"]["request"]["priority"] == priority
            )
            ident = f"{position:06d}"
            waiting[ident] = {
                "id": ident,
                "created_at": ORIGIN + timedelta(seconds=second),
                "deadline": deadline,
                "body": {"request": {"priority": priority, "cost": cost}},
            }
            records.append(
                {"p": priority, "at": second, "c": cost, "ahead": ahead, "deadline": deadline}
            )
            position += 1
        for ident in [k for k, r in waiting.items() if r["deadline"] <= tick]:
            del waiting[ident]
        queue = sorted(
            waiting.values(),
            key=lambda r: (-r["body"]["request"]["priority"], r["deadline"], r["id"]),
        )
        for row in choose(state, queue, ORIGIN + timedelta(seconds=tick))[0]:
            records[int(row["id"])]["wait"] = tick - records[int(row["id"])]["at"]
            del waiting[row["id"]]
    end = hours * 3600
    return [r for r in records if "wait" in r or r["deadline"] <= end]


def poisson(rng, rates, hours=HOURS, life=DAY):
    """rates: {priority: share of the capacity}."""
    out = []
    for p, share in rates.items():
        t, rate = 0.0, share * BUDGET / 3600 / 2.5
        while (t := t + rng.expovariate(rate)) < hours * 3600:
            out.append((t, p, rng.randint(1, 4), t + life))
    return sorted(out)


def bursts(rng, hours=HOURS):
    steady = poisson(rng, {0: 0.04, 3: 0.04, 6: 0.04}, hours)
    peaks = [
        (h * 3600 + rng.random(), 9, rng.randint(1, 4), h * 3600 + DAY)
        for h in range(3, hours, 6)
        for _ in range(38)
    ]
    return sorted(steady + peaks)


def violations(records, weights, budget=BUDGET, interval=INTERVAL, gap=GAP):
    largest = max(r["c"] for r in records)
    bad = 0
    for r in records:
        limit = bound(r["p"], r["ahead"], largest, r["c"], budget, interval, gap, weights)
        waited = r.get("wait", r["deadline"] - r["at"])
        bad += waited > limit + 0.01
    return bad


def summary(records):
    out = {}
    for p in sorted({r["p"] for r in records}):
        mine = [r for r in records if r["p"] == p]
        waits = sorted(r["wait"] / 60 for r in mine if "wait" in r)
        out[p] = {
            "requests": len(mine),
            "delivered_share": round(len(waits) / len(mine), 3),
            "wait_min_p50": round(waits[len(waits) // 2], 1) if waits else None,
            "wait_min_p95": round(waits[int(0.95 * (len(waits) - 1))], 1) if waits else None,
            "wait_min_max": round(waits[-1], 1) if waits else None,
        }
    return out


WORKLOADS = {
    "sustained_1.5x": lambda rng: poisson(rng, {9: 1.5, 0: 0.1, 3: 0.1, 6: 0.1}),
    "sustained_4.5x": lambda rng: poisson(rng, {9: 4.5, 0: 0.1, 3: 0.1, 6: 0.1}),
    "bursts": bursts,
    "load_0.8_ten_classes": lambda rng: poisson(rng, dict.fromkeys(range(10), 0.08)),
}


def compare():
    out, broken = {}, 0
    for label, make in WORKLOADS.items():
        out[label] = {}
        for name in ("strict", "fair", "aging"):
            records = []
            for seed in range(5):
                run = simulate(name, make(Random(seed)))
                if name == "fair":
                    broken += violations(run, {p: p + 1 for p in {r["p"] for r in run}})
                records += run
            out[label][name] = summary(records)
    return out, broken


def random_workloads(count=300):
    """Random budgets, intervals, drain gaps, costs and loads, some of them hostile."""
    broken = checked = 0
    for seed in range(count):
        rng = Random(1000 + seed)
        budget, interval = rng.randint(2, 40), rng.choice([600, 3600, 7200])
        largest = rng.randint(1, max(1, budget // 2))
        gap = rng.randint(1, max(1, int(interval * (1 - largest / budget)) // 60)) * 60
        gap = min(gap, int(interval * (1 - largest / budget)))
        used = rng.sample(range(10), rng.randint(1, 10))
        hours = 12
        arrivals = sorted(
            (
                t := rng.random() * hours * 3600 * rng.choice([0.01, 1]),
                rng.choice(used),
                rng.randint(1, largest),
                t + rng.choice([1800, 7200, DAY]),
            )
            for _ in range(rng.randint(1, 150))
        )
        run = simulate("fair", arrivals, budget, interval, gap, hours)
        checked += len(run)
        if run:
            weights = {p: p + 1 for p in {a[1] for a in arrivals}}
            broken += violations(run, weights, budget, interval, gap)
    return {"workloads": count, "requests": checked, "violations": broken}


def boundary():
    """Two budgets arrive one minute before the end of a window. Units delivered per minute."""
    arrivals = [(58 * 60 + i / 100, 5, 1, DAY) for i in range(2 * BUDGET)]
    out = {}
    for name in ("strict", "fair"):
        delivered = {}
        for r in simulate(name, arrivals, hours=6):
            minute = round((r["at"] + r["wait"]) / 60)
            delivered[minute] = delivered.get(minute, 0) + r["c"]
        out[name] = max(delivered.get(m, 0) + delivered.get(m + 1, 0) for m in delivered) / BUDGET
    return out


def over_http(rounds=40):
    from ais_client import Client
    from alembic import command
    from alembic.config import Config

    from demos.loopback import local_server

    command.upgrade(Config("alembic.ini"), "head")
    from backend.core import issue

    times, cpu, sides = {}, {}, {}
    with local_server() as base:
        for name in ("strict", "fair"):
            org = uuid4().hex
            kid, key = issue(org, "manager", ("sync",))
            client = Client(base, key, timeout=60)
            ws = client.sync("create_workspace", request_id="w", members=[])["workspace"]
            client.set_attention_policy(
                {
                    "workspace": ws,
                    "budget": 10**6,
                    "interval_seconds": 3600,
                    "discipline": name,
                }
            )
            sides[name], times[name], cpu[name] = (client, ws, kid), [], []
        until = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
        for r in range(rounds + 2):
            for name in ("strict", "fair")[:: 1 if r % 2 else -1]:
                client, ws, kid = sides[name]
                for i in range(8):
                    client.request_attention(
                        {
                            "workspace": ws,
                            "recipient": kid,
                            "request_id": f"{r}-{i}",
                            "text": "x",
                            "priority": i,
                            "cost": 1 + i % 3,
                            "deadline": until,
                        }
                    )
                start, burnt = perf_counter(), process_time()
                assert len(client.drain_attention(ws)["delivered"]) == 8
                if r >= 2:  # two warm-up rounds
                    times[name].append(1000 * (perf_counter() - start))
                    cpu[name].append(1000 * (process_time() - burnt))
        for client, *_ in sides.values():
            client.close()
    return {
        name: {
            "drain_8_ms_p50": round(median(times[name]), 2),
            "client_and_server_cpu_ms_mean": round(sum(cpu[name]) / rounds, 2),
        }
        for name in times
    }


def main():
    http = over_http()  # binds the engine to the test database before the service is imported
    tables, broken = compare()
    randomized = random_workloads()
    edges = boundary()

    def longest(load, name):
        return tables[load][name][0]["wait_min_max"]

    low = {n: tables["sustained_1.5x"][n][0]["delivered_share"] for n in ("strict", "fair")}
    busy = tables["load_0.8_ten_classes"]
    growth = {
        n: longest("sustained_4.5x", n) / longest("sustained_1.5x", n) for n in ("fair", "aging")
    }
    return {
        "lot": "T98",
        "kind": "simulation_of_the_shipped_functions_and_loopback_http",
        "machine": "shared and busy during the run",
        "verdicts": {
            "H1_strict_starves_and_fair_does_not": low["strict"] < 0.05 and low["fair"] == 1,
            "H2_no_wait_above_the_bound": broken == 0 and randomized["violations"] == 0,
            "H3_urgent_p95_at_most_doubles": busy["fair"][9]["wait_min_p95"]
            <= 2 * busy["strict"][9]["wait_min_p95"],
            "H4_boundary": edges["strict"] == 2 and edges["fair"] <= 1 + 1 / 60,
            "H5_isolation_from_other_loads": growth["aging"] > 2 and growth["fair"] < 1.25,
            "H6_http_overhead": http["fair"]["drain_8_ms_p50"]
            <= 1.1 * http["strict"]["drain_8_ms_p50"],
        },
        "bound_minutes_empty_class": {
            p: round(bound(p, 0, 4, 4, BUDGET, INTERVAL, GAP, {0: 1, 3: 4, 6: 7, 9: 10}) / 60, 1)
            for p in (0, 3, 6, 9)
        },
        "longest_wait_growth_of_priority_0": {k: round(v, 2) for k, v in growth.items()},
        "budgets_within_one_minute": edges,
        "random_workloads": randomized,
        "http": http,
        "workloads": tables,
    }


if __name__ == "__main__":
    report = json.dumps(main(), indent=1)
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(report + "\n", encoding="utf-8", newline="\n")
    print(report)
