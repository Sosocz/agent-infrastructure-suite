"""Independent checks of the prototypes: brute force on small cases, tampering, host contract.

python -m pytest research/next/test_next.py -q
"""

import json
import random
import shutil
import subprocess
import sys
from itertools import combinations, product
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import host
from common import engine
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

ROOT = HERE.parents[1]


def test_calibrate_covers_by_enumeration_of_every_sample():
    e = engine("calibrate")
    for size, drawn, risk in ((8, 3, 0.05), (9, 5, 0.1), (10, 4, 0.025)):
        for good in range(size + 1):
            items = [1] * good + [0] * (size - good)
            draws = [sum(items[i] for i in c) for c in combinations(range(size), drawn)]
            spans = [e.bounds(size, drawn, h, risk) for h in draws]
            assert sum(lo > good for lo, _ in spans) <= risk * len(draws)
            assert sum(hi < good for _, hi in spans) <= risk * len(draws)


CHOICES = [(m, a) for m in ("joint", "split") for a in (0.05, 0.2, 0.5)]


def test_calibrate_two_strata_cover_by_enumeration():
    e = engine("calibrate")
    for a, b in product(range(7), range(6)):
        miss, total = [0] * len(CHOICES), 0
        for x in combinations(range(6), 3):
            for y in combinations(range(5), 3):
                s = [
                    {"size": 6, "labelled": 3, "successes": sum(i < a for i in x)},
                    {"size": 5, "labelled": 3, "successes": sum(i < b for i in y)},
                ]
                total += 1
                for k, (method, alpha) in enumerate(CHOICES):
                    lo, hi = e.certify(s, alpha, method)
                    miss[k] += not lo - 1e-12 <= (a + b) / 11 <= hi + 1e-12
        assert all(m <= alpha * total for m, (_, alpha) in zip(miss, CHOICES))


def test_allocation_spends_the_budget():
    e = engine("calibrate")
    rng = random.Random(1)
    for _ in range(300):
        sizes = [rng.randint(0, 40) for _ in range(3)]
        live = sum(s > 0 for s in sizes)
        if not live:
            continue
        budget = rng.randint(live, sum(sizes))
        out = e.allocate(sizes, budget)
        assert sum(out) == budget and all(0 <= o <= s and (o or not s) for o, s in zip(out, sizes))


def test_gate_topmost_bad_nodes_never_exceed_the_risk():
    """The proof's sum, computed on whole trees of histories with every node marked good or bad at random."""
    e, rng = engine("adaptive_gate"), random.Random(3)

    def spent(share, depth, horizon):
        total = 0.0
        for gap in range(1, 7):
            level = share * e.weight(gap, horizon)
            bad = rng.random() < 0.3 or depth == 0
            total += level if bad else spent(level, depth - 1, horizon)
        return total

    for horizon in (None, 6):
        for _ in range(200):
            assert spent(0.05, 4, horizon) <= 0.05 + 1e-12
    gate = e.Gate([0] * 40)
    assert (
        gate.submit([1] * 40) and gate.level() == 0.05 / 4
    )  # a promotion at the first gap keeps its level


def test_gate_family_wise_error_by_enumeration_of_every_task_set():
    """Six tasks, three fixed candidates per history, every joint outcome: exact probability of a false promotion."""
    e = engine("adaptive_gate")
    n, wrong = 6, 0
    base = list(product((0, 1), repeat=n))
    for incumbent in base[::7]:
        for a in base:
            gate = e.Gate(incumbent, 0.4)
            first = gate.submit(a)
            for b in base:
                again = e.Gate(incumbent, 0.4)
                assert again.submit(a) == first
                wrong += first or again.submit(b)
    assert wrong / (len(base[::7]) * len(base) ** 2) <= 0.4


def test_gate_refuses_graded_scores_and_counts_a_family_once():
    e = engine("adaptive_gate")
    with pytest.raises(ValueError, match="binary_outcomes_required"):
        e.Gate([0.75] * 10)
    with pytest.raises(ValueError, match="binary_outcomes_required"):
        e.Gate([0] * 10).submit([0.5] * 10)
    copies = e.Gate([0] * 12, units=[0] * 6 + [1] * 6)
    assert len(copies.kept) == 2 and not copies.submit([1] * 12)
    assert e.Gate([0] * 12).submit([1] * 12)


def test_gate_sign_test_is_exact():
    e = engine("adaptive_gate")
    for n in range(1, 11):
        for wins in range(n + 1):
            brute = sum(sum(o) >= wins for o in product((0, 1), repeat=n)) / 2**n
            assert e.sign_p(wins, n - wins) == brute


def test_effects_claims_and_shortest_counter_examples():
    e = engine("effects")
    r = {s: e.explore(s) for s in e.STRATEGIES}
    assert {s for s in r if r[s]["max_effects"] == 1} == {
        "record_unknown",
        "key_forever",
        "expiring",
        "versioned",
    }
    assert {s for s in r if r[s]["can_end_unknown"]} == {"record_unknown"}
    assert not any(x["false_done"] for x in r.values()) and all(
        x["can_end_done"] for x in r.values()
    )
    assert "request applied, response lost" in r["lookup"]["duplicate_history"]


def test_versioned_write_survives_stale_reads_and_the_deadline_does_not():
    e = engine("effects")
    e.OTHERS = 2
    for attempts in range(1, 5):
        r = e.explore("versioned", attempts, stale=True)
        assert r["max_effects"] == 1 and not r["false_done"] and r["can_end_done"]
    assert e.explore("expiring", stale=True)["max_effects"] > 1


def test_crash_experiment_agrees_with_the_model():
    """The model says who can duplicate. No strategy it clears may have duplicated under real kills."""
    e = engine("effects")
    runs = json.loads((HERE / "results" / "effects_crash.json").read_text())["runs"]
    for name, r in runs.items():
        strategy, stale = name.removesuffix("_stale_reads"), name.endswith("_stale_reads")
        assert (r["duplicated"] > 0) == (e.explore(strategy, stale=stale)["max_effects"] > 1), name
        assert r["declared_done_but_absent"] == 0


def test_crossing_evidence_is_a_supermartingale():
    """Exact expectation over every outcome sequence: at most 1 for every rate on the wrong side of c."""
    from math import comb, exp

    e = engine("blame")
    for n, c, p in product((1, 5, 12), (0.3, 0.5), (0.0, 0.1, 0.3, 0.5, 0.8, 1.0)):
        up, down = (
            sum(
                comb(n, k) * p**k * (1 - p) ** (n - k) * exp(e.evidence(k, n - k, c)[side])
                for k in range(n + 1)
            )
            for side in (0, 1)
        )
        assert p > c or up <= 1 + 1e-9
        assert p < c or down <= 1 + 1e-9


def test_crossing_never_names_a_harmless_step_on_hostile_shapes():
    e, rng = engine("blame"), random.Random(11)
    named = harmless = refused = 0
    for _ in range(200):
        rate = [rng.choice((0.1, 0.3, 0.7, 0.9)) for _ in range(12)] + [0.0]
        search = e.Crossing(12, 0.1)
        while (t := search.state()["replay_from"]) is not None:
            search.add(t, rng.random() < rate[t])
        s = search.state()["step"]
        named += s is not None
        refused += (
            s is None and rate[0] > 0.5
        )  # refusing is only right when a full rerun really fails
        harmless += s is not None and not rate[s - 1] > 0.5 > rate[s]
    assert named > 80 and refused / 200 < 0.1 and harmless / 200 < 0.1


def test_labels_observer_catches_a_silent_read():
    e = engine("labels")
    key, eye = (Ed25519PrivateKey.from_private_bytes(bytes([i]) * 32) for i in (1, 9))
    pub = [k.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex() for k in (key, eye)]
    broker = e.Broker(eye)
    root = e.seal(key, "a", "0" * 64, ["web"], [])
    root["observed"] = broker.receipt("s0", root["body"])
    name = e.digest(root["body"])
    broker.put(name, "text")
    assert broker.open("s1", name) == "text"
    lie = e.seal(key, "a", "1" * 64, [], [])
    with pytest.raises(ValueError, match="unobserved_envelope"):
        e.verify([root, lie], {"a": pub[0]}, {}, pub[1])
    lie["observed"] = broker.receipt("s1", lie["body"])
    with pytest.raises(ValueError, match="undeclared_read"):
        e.verify([root, lie], {"a": pub[0]}, {}, pub[1])
    lie["observed"]["reads"] = []
    with pytest.raises(ValueError, match="unobserved_envelope"):
        e.verify([root, lie], {"a": pub[0]}, {}, pub[1])
    honest = e.seal(key, "a", "1" * 64, ["web"], [], [name])
    honest["observed"] = broker.receipt("s1", honest["body"])
    assert len(e.verify([root, honest], {"a": pub[0]}, {}, pub[1])) == 2


def test_blame_is_calibrated_on_average():
    e = engine("blame")
    rng, wrong = random.Random(5), 0
    for _ in range(300):
        s, replays = rng.randint(1, 16), []
        while (d := e.decide(16, 0.8, 0.2, 0.1, replays))["step"] is None:
            t = d["replay_from"]
            replays.append((t, rng.random() < (0.8 if t < s else 0.2)))
        wrong += d["step"] != s
    assert wrong / 300 < 0.1 + 3 * (0.09 / 300) ** 0.5


def test_labels_release_needs_the_owner_and_the_exact_body():
    e = engine("labels")
    keys = {
        n: Ed25519PrivateKey.from_private_bytes(bytes([i]) * 32)
        for i, n in enumerate(("a", "b"), 1)
    }
    public = {
        n: k.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        for n, k in keys.items()
    }
    root = e.seal(keys["a"], "a", "0" * 64, ["web"], ["salary"])
    parent = e.digest(root["body"])
    child = e.seal(keys["b"], "b", "1" * 64, ["web"], [], [parent])
    with pytest.raises(ValueError, match="label_downgrade"):
        e.verify([root, child], public, {"salary": "a"})
    child["releases"] = [e.release(keys["b"], "b", "salary", child["body"])]
    with pytest.raises(ValueError, match="bad_release"):
        e.verify([root, child], public, {"salary": "a"})
    child["releases"] = [e.release(keys["a"], "a", "salary", child["body"])]
    assert (
        e.verify([root, child], public, {"salary": "a"})[e.digest(child["body"])]["secrets"] == []
    )
    other = e.seal(keys["b"], "b", "2" * 64, ["web"], [], [parent], child["releases"])
    with pytest.raises(ValueError, match="bad_release"):
        e.verify([root, other], public, {"salary": "a"})


def test_frontier_error_is_exact_over_every_joint_outcome():
    """Two configurations, both bad, dependent losses: exact probability of returning a bad one."""
    e = engine("frontier")
    for joint in ({(0, 0): 0.6, (1, 1): 0.4}, {(0, 0): 0.2, (1, 0): 0.4, (0, 1): 0.4}):
        for limit, delta in ((0.39, 0.2), (0.35, 0.1)):
            wrong = 0.0
            for units in product(joint, repeat=6):
                chance = 1.0
                for u in units:
                    chance *= joint[u]
                losses = [[u[i] for u in units] for i in (0, 1)]
                wrong += chance * (e.frontier(losses, limit, delta)["chosen"] is not None)
            assert wrong <= delta


def test_horizon_matches_the_known_cases_and_contains_every_compatible_law():
    e = engine("horizon")
    r = e.horizon([3, 7], 4, 0)  # one trial: Jensen below, all-or-nothing tasks above
    assert abs(r["lower"] - 0.7**4) < 1e-3 and abs(r["upper"] - 0.7) < 1e-3
    assert e.horizon([1, 1, 2, 6], 3, 0)["lower"] <= 0.6 <= e.horizon([1, 1, 2, 6], 3, 0)["upper"]
    from math import comb

    rng = random.Random(4)
    for _ in range(150):
        m, k = rng.randint(1, 5), rng.randint(2, 60)
        rates = [rng.random() ** 0.3 for _ in range(rng.randint(1, 4))]  # off the grid on purpose
        weights = [rng.random() for _ in rates]
        weights = [w / sum(weights) for w in weights]
        moments = [
            sum(w * comb(m, j) * p**j * (1 - p) ** (m - j) for p, w in zip(rates, weights))
            for j in range(m + 1)
        ]
        truth = sum(w * p**k for p, w in zip(rates, weights))
        low = e._lowest([x - 1e-9 for x in moments], [x + 1e-9 for x in moments], e._streak(k), 1)
        high = -e._lowest(
            [x - 1e-9 for x in moments], [x + 1e-9 for x in moments], e._streak(k), -1
        )
        assert low - 1e-9 <= truth <= high + 1e-9
        assert low > -0.05 and high < 1.05


REQUESTS = {
    p.parent.name: json.loads(p.read_text(encoding="utf-8"))["examples"][0]["payload"]
    for p in host.BRICKS.glob("*/lab.json")
}


@pytest.mark.parametrize("name", sorted(p.name for p in host.BRICKS.iterdir()))
def test_every_brick_honours_the_host_contract(name):
    first, second = host.run(name, REQUESTS[name]), host.run(name, REQUESTS[name])
    assert first == second and first["result"]["assumptions"]


def test_host_refuses_bad_bricks(tmp_path):
    def brick(code=None, **change):
        folder = tmp_path / "effects"
        shutil.rmtree(folder, ignore_errors=True)
        shutil.copytree(host.BRICKS / "effects", folder)
        path = folder / "manifest.json"
        path.write_text(json.dumps(json.loads(path.read_text()) | change))
        if code:
            (folder / "engine.py").write_text(code)

    def refused(match):
        with pytest.raises(host.Refused, match=match):
            host.run("effects", {"strategy": "replay"}, tmp_path)

    brick(can_execute=True)
    refused("only_pure")
    brick(surprise=1)
    refused("invalid_manifest")
    brick("from backend import missions")
    refused("undeclared_import:backend")
    brick("import time; time.sleep(30)", timeout_seconds=1)
    refused("timeout")
    brick("print('{}')")
    refused("incomplete_output")
    with pytest.raises(host.Refused, match="unknown_brick"):
        host.run("../effects", {}, tmp_path)


def test_core_and_portal_are_byte_identical_to_the_pilot_reference():
    branch = subprocess.run(["git", "branch", "--show-current"], cwd=ROOT, capture_output=True, text=True, check=False)
    if not branch.stdout.startswith("research/"):
        pytest.skip("a rule of the laboratory branch: the product itself has moved on since the pilot")
    changed = subprocess.run(
        ["git", "diff", "--name-only", "AIS-PILOTE-20261223", "--", "backend", "apps", "sdk"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout.split()  # fmt: skip
    # The tag holds the pilot source archive only. Files it never contained are not a change of the core.
    pilot = set(
        subprocess.run(
            ["git", "ls-tree", "-r", "--name-only", "AIS-PILOTE-20261223"],
            cwd=ROOT, capture_output=True, text=True, check=True,
        ).stdout.split()
    )  # fmt: skip
    # On the laboratory branch, one file of the portal differs: the menu gains one entry and nothing else.
    menu = "apps/dashboard/app/layout.tsx"
    assert not [p for p in changed if p in pilot and p != menu]
    lines = subprocess.run(
        ["git", "diff", "-U0", "AIS-PILOTE-20261223", "--", menu],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    removed = [x[1:] for x in lines if x[0] == "-" and not x.startswith("---")]
    added = [x[1:] for x in lines if x[0] == "+" and not x.startswith("+++")]
    assert [x.replace('["/lab", "Lab"], ', "") for x in added] == removed
