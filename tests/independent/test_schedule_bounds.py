from random import Random

from backend.engines.topology import analytical_bounds, best_hint
from tests.independent.test_topology import exhaustive


def test_capacity_price_strictly_improves_minimum_cost():
    tasks = {
        str(i): {
            "parents": [],
            "options": {"x": {"duration": 4, "cost": 0}, "y": {"duration": 1, "cost": 9}},
        }
        for i in range(3)
    }
    result = analytical_bounds(tasks, 5)
    assert result["cost"] == 6 and result["duration"] == 2
    assert result["price_sixteenths"] == 48


def test_duration_bound_respects_shared_specialists_and_external_options():
    # Four tasks use only the two specialists. The last can also use a third
    # agent, so it must not count towards the specialists' mandatory workload.
    tasks = {
        task: {
            "parents": [],
            "options": {agent: {"duration": duration, "cost": 1} for agent in agents},
        }
        for task, duration, agents in [
            ("compile", 3, ("a",)),
            ("review", 3, ("b",)),
            ("test", 3, ("a", "b")),
            ("retest", 3, ("a", "b")),
            ("report", 3, ("a", "b", "c")),
        ]
    }
    # Pooled workload gives 5, critical path 3, specialists 12 / 2 = 6.
    assert exhaustive(tasks, 6, 5) == (5, 6)
    assert analytical_bounds(tasks, 6)["duration"] == 6


def test_bounds_and_witness_against_small_optima():
    rng = Random(5700)
    feasible = 0
    improved = 0
    for _ in range(160):
        tasks = {}
        for i in range(rng.randint(1, 5)):
            tasks[str(i)] = {
                "parents": [k for k in tasks if rng.random() < 0.25],
                "options": {
                    a: {"duration": rng.randint(1, 6), "cost": rng.randint(0, 20)}
                    for a in rng.sample(list("abc"), rng.randint(1, 3))
                },
            }
        d = rng.randint(2, 18)
        lower = analytical_bounds(tasks, d)
        # Reconstruct the prior bound independently in parent-first generation order.
        finish = {}
        work, agents = 0, set()
        for name, row in tasks.items():
            duration = min(option["duration"] for option in row["options"].values())
            agents.update(row["options"])
            work += duration
            finish[name] = duration + max((finish[p] for p in row["parents"]), default=0)
        prior = max(max(finish.values()), (work + len(agents) - 1) // len(agents))
        assert lower["duration"] >= prior
        improved += lower["duration"] > prior
        opt = exhaustive(tasks, d, 1000)
        candidate = best_hint(tasks, d, 1000)
        if opt is None:
            assert candidate is None
            continue
        feasible += 1
        assert lower["cost"] <= opt[0] and lower["duration"] <= opt[1]
        assert lower["objective"] <= opt[0] * (d + 1) + opt[1]
        if candidate:
            slots, cost, end, _ = candidate
            assert opt <= (cost, end) and end <= d
            assert set(slots) == set(tasks)
            assert cost == sum(tasks[k]["options"][s["agent"]]["cost"] for k, s in slots.items())
            assert end == max(s["end"] for s in slots.values())
            occupied = set()
            for k, s in slots.items():
                assert s["end"] - s["start"] == tasks[k]["options"][s["agent"]]["duration"]
                assert all(slots[p]["end"] <= s["start"] for p in tasks[k]["parents"])
                for time in range(s["start"], s["end"]):
                    assert (s["agent"], time) not in occupied
                    occupied.add((s["agent"], time))
    assert feasible > 60
    assert improved > 0
