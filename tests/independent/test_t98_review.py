"""Independent review of T92 to T97. Oracles here share no code with the modules they check."""

import random
from fractions import Fraction
from functools import cache
from math import exp, log
from time import sleep, time_ns
from uuid import uuid4

import pytest
from ais_client.federation import Issuer, entry_hash, pull
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy import text

from backend.engines import autonomy, federation, privacy
from tests.api.test_autonomy_api import ACTION, world  # noqa: F401
from tests.api.test_conclusion_web_api import OPTS, get, put, web  # noqa: F401
from tests.api.test_federation_api import C1, C2, claim, nodes, trust  # noqa: F401

# --- autonomy ---


def ladder(call, **changes):
    ident = call("boss", "POST", "", call.spec | {"request_id": uuid4().hex} | changes)["id"]
    return ident


def redeemed(call, ident, **kw):
    body = {"request_id": uuid4().hex, "action_sha256": ACTION, "loss": 1, "reversible": True} | kw
    p = call("boss", "POST", f"/{ident}/permits", body)
    if p["state"] == "awaiting_approval":
        call("second", "POST", f"/{ident}/permits/{p['id']}/approve")
    call("boss", "POST", f"/{ident}/permits/{p['id']}/redeem", {"action_sha256": ACTION})
    return p


def test_evidence_of_the_previous_model_is_not_credited_to_the_next(world):  # noqa: F811
    old = [redeemed(world, world.id) for _ in range(16)]
    world("boss", "POST", f"/{world.id}/reset", {"model_revision": "m2", "reason": "upgrade"})
    for p in old:
        world("observer", "POST", f"/{world.id}/observe", world.close(p, "success"))
    report = world("boss", "GET", f"/{world.id}")
    assert (report["model_revision"], report["level"], report["units"]) == ("m2", 0, 0)


def test_unanswered_outcomes_hold_back_a_promotion(world):  # noqa: F811
    # Half of the actions failed and nobody has said so yet: the rate is far above 30%.
    acted = [redeemed(world, world.id) for _ in range(32)]
    for p in acted[::2]:
        world("observer", "POST", f"/{world.id}/observe", world.close(p, "success"))
    assert world("boss", "GET", f"/{world.id}")["level"] == 0


def test_silence_does_not_renew_the_evidence(world):  # noqa: F811
    ident = ladder(world, evidence_ttl_seconds=2, alarm_run=10**9)
    for _ in range(40):
        p = redeemed(world, ident)
        done = world("observer", "POST", f"/{ident}/observe", world.close(p, "success"))
        if done["level"]:
            break
    assert done["level"] == 1
    redeemed(world, ident, outcome_seconds=1)
    sleep(2.3)
    assert world("boss", "GET", f"/{ident}")["level"] == 0


def test_the_agent_key_never_sees_the_audit_draw(world):  # noqa: F811
    from fastapi.testclient import TestClient

    from backend import core
    from backend.main import app

    _, key = core.issue(world.org, "manager", ("audit",))
    with core.engine.begin() as conn:  # make that key the ladder's agent
        conn.execute(text("SELECT set_config('suite.org',:o,true)"), {"o": world.org})
        agent = conn.execute(
            text("SELECT id FROM api_keys WHERE digest=:d"), {"d": core.digest(key)}
        ).scalar_one()
    ident = ladder(world, agent=agent)
    redeemed(world, ident)
    page = TestClient(app).get(f"/v1/audit/autonomy/{ident}/permits", headers={"X-API-Key": key})
    assert "audited" not in page.text


def test_promotion_risk_at_the_boundary_is_below_its_share():
    """Exact law of the first crossing for a failure rate equal to the limit."""
    for theta, risk in ((0.3, 100_000), (0.05, 200_000)):
        goal = log(2 * 1_000_000 / risk)
        alive, crossed = {0: 1.0}, 0.0
        for n in range(1, 400):
            step = {}
            for k, p in alive.items():
                step[k] = step.get(k, 0) + p * (1 - theta)
                step[k + 1] = step.get(k + 1, 0) + p * theta
            alive = {}
            for k, p in step.items():
                if autonomy.promotion_log_e(n, k, theta) >= goal:
                    crossed += p
                else:
                    alive[k] = p
        assert 0 < crossed <= risk / 2 / 1_000_000


def test_mean_run_between_false_alarms():
    rng = random.Random(98)
    spec = autonomy.Ladder(
        levels=[{"name": "a", "max_failure_ppm": 200_000, "max_loss": 1, "audit_ppm": 1}],
        risk_ppm=1,
        alarm_run=20,
        evidence_ttl_seconds=1,
    )
    runs = []
    for _ in range(300):
        state, n = autonomy.start(spec) | {"level": 1}, 0
        while state["level"] and n < 2000:
            n += 1
            autonomy.observe(spec, state, "failure" if rng.random() < 0.2 else "success", n)
        runs.append(n)
    assert sum(runs) / len(runs) >= 20


# --- federation ---


def test_a_fork_is_proved_when_one_history_rotated_its_key(nodes):  # noqa: F811
    a, b = nodes(), nodes()
    key = Ed25519PrivateKey.generate()
    front, back = Issuer(key), Issuer(key)
    for n in (a, b):
        trust(n, front)
    a.federation.append([claim(front, C1)])
    b.federation.append([back.rotate(Ed25519PrivateKey.generate()), claim(back, C2)])
    assert pull(a.federation, b.federation)["forks"] == [front.id]
    assert pull(b.federation, a.federation)["forks"] == [front.id]


def test_agreement_ends_when_a_known_later_statement_starts():
    now = time_ns() // 1000
    x, y = Issuer(Ed25519PrivateKey.generate()), Issuer(Ed25519PrivateKey.generate())
    first = x.claim("s", C1, schema="v", license="l", ttl_seconds=600, at_us=now)
    later = y.append(
        first["body"]
        | {"content_sha256": C2, "observed_at_us": now + 10**7, "expires_at_us": now + 10**9},
        at_us=now,
    )
    entries = {entry_hash(e): e for e in (first, later)}
    trusted = {
        i.id: {"state": "active", "namespaces": ["s"], "max_silence_us": 10**9, "head_at_us": now}
        for i in (x, y)
    }
    latest = {(e["issuer"], "s"): h for h, e in entries.items()}

    def at(t):
        return federation.judge("s", entries, trusted, set(), latest, t)

    answer = at(now)
    assert answer["status"] == "agreed"
    assert at(answer["valid_until_us"] - 1)["status"] == "agreed"


# --- private statistics ---


def law(s2, reach):
    weights = {y: exp(-(y**2) / (2 * s2)) for y in range(-reach, reach + 1)}
    total = sum(weights.values())
    return {y: w / total for y, w in weights.items()}


@pytest.mark.parametrize("s2", [Fraction(1, 3), Fraction(5, 2), Fraction(20)])
def test_sampler_follows_the_enumerated_law(monkeypatch, s2):
    rng = random.Random(5)
    monkeypatch.setattr(privacy, "randbelow", rng.randrange)
    n, seen = 6000, {}
    for _ in range(n):
        y = privacy.discrete_gaussian(s2)
        seen[y] = seen.get(y, 0) + 1
    expected = law(float(s2), 40)
    cells = [y for y, p in expected.items() if p * n >= 10]
    chi2 = sum((seen.get(y, 0) - n * expected[y]) ** 2 / (n * expected[y]) for y in cells)
    assert chi2 < len(cells) + 5 * (2 * len(cells)) ** 0.5


def test_enumerated_privacy_loss_respects_the_announced_guarantees():
    for shift, rho in ((1, 50_000), (3, 200_000), (1, 2_000_000)):
        s2 = float(privacy.noise_parameter(shift**2, rho))
        p = law(s2, int(12 * s2**0.5) + 20)
        both = [(p[y], p[y - shift]) for y in p if p.get(y - shift)]
        for order in (1.5, 2, 5):
            renyi = log(sum(q * (a / q) ** order for a, q in both)) / (order - 1)
            assert renyi <= order * rho / 1e6 + 1e-9
        eps = privacy.epsilon(rho, 1e-6)
        assert sum(max(0.0, a - exp(eps) * q) for a, q in both) <= 1e-6
        width = privacy.half_width_95(shift**2, rho)
        assert sum(v for y, v in p.items() if abs(y) >= width) <= 0.05


# --- conclusions ---


def verdicts(facts, branches):
    """Plain recursive reading of the documented rules."""

    @cache
    def answer(name):
        best = {}
        for (c, _), rule in branches.items():
            if c == name and rule:
                score = value(rule)
                best[rule["s"]] = max(best.get(rule["s"], 0), score)
        winners = [s for s, v in best.items() if v == 2]
        if len(winners) > 1:
            return "contested", best
        if winners:
            return "supported", best
        return ("contradicted" if best and not any(best.values()) else "recheck"), best

    def holds(p):
        if p["kind"] == "fact":
            version, present = facts[p["fact"]]
            pin = p.get("version")
            if p["match"] == "content":
                version, pin = version.split(".")[0], pin.split(".")[0]
            return None if p["match"] != "any" and version != pin else present
        status, best = answer(p["claim"])
        pin = p.get("statement_sha256")
        if pin:
            if best.get(pin) == 0:
                return False
            return True if best.get(pin) == 2 and status == "supported" else None
        return {"supported": True, "contradicted": False}.get(status)

    def value(rule):
        out = [holds(p) for p in rule["excludes"]]
        groups = [[holds(p) for p in g] for g in rule["supports"]]
        if True in out or all(False in g for g in groups):
            return 0
        return 2 if all(x is False for x in out) and any(all(g) for g in groups) else 1

    return {c: answer(c)[0] for c, _ in branches}


@pytest.mark.parametrize("seed", [1, 2])
def test_incremental_web_equals_a_naive_reading(web, seed):  # noqa: F811
    api, source, ident = web
    rng = random.Random(seed)
    facts, branches, revisions = {}, {}, {}

    def say(name):
        facts[name] = (f"{rng.choice('vw')}.{uuid4().hex[:6]}", rng.random() < 0.7)
        source.say(name, *facts[name])

    def premise():
        known = sorted({c for c, _ in branches})
        if known and rng.random() < 0.5:
            pin = {"statement_sha256": rng.choice((C1, C2))} if rng.random() < 0.5 else {}
            return {"kind": "claim", "claim": rng.choice(known)} | pin
        name, match = rng.choice(sorted(facts)), rng.choice(("exact", "content", "any"))
        pin = {} if match == "any" else {"version": facts[name][0]}
        return {"kind": "fact", "feed": source.feed, "fact": name, "match": match} | pin

    def distinct(n):
        found = {}
        for _ in range(n):
            p = premise()
            found[p["kind"], p.get("claim", p.get("fact"))] = p
        return list(found.values())

    for name in "xyz":
        say(name)
    for step in range(45):
        roll = rng.random()
        if roll < 0.35:
            say(rng.choice("xyz"))
        elif roll < 0.45 and any(branches.values()):
            c, b = key = rng.choice([k for k, r in branches.items() if r])
            body = {"request_id": uuid4().hex, "claim": c, "branch": b, "reason": "r"}
            body["previous_revision"] = revisions[key]
            revisions[key] = api("POST", f"audit/web/{ident}/withdraw", body, **OPTS)["revision"]
            branches[key] = None
        else:
            key = (f"c{rng.randrange(9)}", rng.choice(("main", "alt")))
            supports, s = [distinct(2) for _ in range(rng.choice((1, 2)))], rng.choice((C1, C2))
            used = {p.get("fact") for g in supports for p in g}
            excludes = [p for p in distinct(1) if p["kind"] == "fact" and p["fact"] not in used]
            if rng.random() < 0.7:
                excludes = []
            graph = {}
            for (c, b), r in (branches | {key: {"supports": supports}}).items():
                for g in r["supports"] if r else ():
                    graph.setdefault(c, set()).update(p["claim"] for p in g if "claim" in p)
            reach, todo = set(), set(graph.get(key[0], ()))
            while todo:
                c = todo.pop()
                if c not in reach:
                    reach.add(c)
                    todo |= graph.get(c, set())
            extra = {"previous_revision": revisions[key]} if key in revisions else {}
            answer = put(
                api, ident, key[0], supports, s, branch=key[1], excludes=excludes,
                code=422 if key[0] in reach else 200, **extra,
            )  # fmt: skip
            if key[0] in reach:
                assert answer["detail"] == "cycle"
                continue
            branches[key], revisions[key] = (
                {"s": s, "supports": supports, "excludes": excludes},
                answer["revision"],
            )
        if step % 3 == 2:
            api("POST", f"audit/web/{ident}/refresh", **OPTS)
            for c, status in verdicts(facts, branches).items():
                row = get(api, ident, c)
                assert (row["status"], row["current"]) == (status, True)


def test_every_new_table_forces_tenant_isolation(db):
    with db.connect() as conn:
        rows = conn.execute(
            text(
                """SELECT c.relname,c.relrowsecurity AND c.relforcerowsecurity,
                     (SELECT count(*) FROM pg_policy p WHERE p.polrelid=c.oid
                        AND p.polqual IS NOT NULL AND p.polwithcheck IS NOT NULL)
                   FROM pg_class c WHERE c.relkind='r' AND c.relname ~ '^(web|fed)_'"""
            )
        ).all()
    assert len(rows) == 11
    assert all(forced and policies == 1 for _, forced, policies in rows)
