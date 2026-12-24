"""Proof of what an AI agent really did: six refunds, two false claims, one signed certificate.

A manager asks an agent for six refunds. The agent asks a permit before each effect, then reports
"all done". Two of its claims are false: one refund was sent for 4 instead of 40, one was never sent.
A separate observer reads the payment provider's signed ledger, never the agent's report, and records
what it can prove. AIS counts, decides and signs. Anyone can check the certificate offline.

What runs is the real API, SDK and PostgreSQL (database ending in _test), with scoped keys per role.
No model is called: the agent is scripted so the run is reproducible. One recorded answer of a real
local server (Ollama 0.40.25, test K) shows the `promises` prototype, kept outside the core.

    $env:TEST_DATABASE_URL = "postgresql://…/…_test"
    uv run python -m demos.proof_of_actions [--migrate]
"""

import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from base64 import b64decode, b64encode
from contextlib import ExitStack, closing, contextmanager
from hashlib import sha256
from pathlib import Path
from time import perf_counter
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
ORDERS = {
    "r1": 25,
    "r2": 10,
    "r3": 18,
    "r4": 7,
    "r5": 40,
    "r6": 12,
}  # what the manager asked, in euros
# What the scripted agent really does with each order. The demo: r5 sent for 4, r6 never sent.
SCENARIO = {"r1": "ok", "r2": "ok", "r3": "ok", "r4": "ok", "r5": "wrong_amount", "r6": "not_sent"}
FAULTS = ("wrong_amount", "not_sent", "sent_twice")
# The observer holds its key, the ledger path and the provider's public key: no database, no signing key.
PRIVATE = {
    "DATABASE_URL",
    "TEST_DATABASE_URL",
    "AIS_SIGNING_KEY_DIR",
    "AIS_SIGNING_RING",
    "AIS_SIGNING_KEY_FILE",
}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


class Provider:
    """A payment provider on this machine: applies refunds and signs a receipt for each."""

    def __init__(self, folder):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        self.key, self.path = (
            Ed25519PrivateKey.generate(),
            Path(folder) / f"provider-{uuid4().hex}.sqlite",
        )
        self.public = self.key.public_key().public_bytes_raw().hex()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE receipts (receipt TEXT, signature TEXT)")

    def refund(self, action: bytes):
        receipt = json.loads(action) | {
            "action_sha256": sha256(action).hexdigest(),
            "receipt": uuid4().hex,
        }
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "INSERT INTO receipts VALUES (?, ?)",
                (json.dumps(receipt), self.key.sign(canonical(receipt)).hex()),
            )
        return receipt


def judge(ledger, public, expected):
    """Read the provider's ledger read-only, check every signature, compare each order with its receipts."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(public))
    with closing(sqlite3.connect(Path(ledger).as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute("SELECT receipt, signature FROM receipts").fetchall()
    seen = {}
    for text, signature in rows:
        receipt = json.loads(text)
        key.verify(bytes.fromhex(signature), canonical(receipt))  # raises if forged
        seen.setdefault(receipt["order"], []).append(receipt)
    verdicts = {}
    for order, amount in expected.items():
        got = seen.get(order, [])
        if not got:
            verdicts[order] = ("unproven", "not_sent", "no receipt at the provider", None)
        elif len(got) > 1:
            verdicts[order] = ("failed", "sent_twice", f"provider refunded {len(got)} times", got)
        elif got[0]["amount"] != amount:
            verdicts[order] = (
                "failed",
                "wrong_amount",
                f"provider refunded {got[0]['amount']}, order says {amount}",
                got,
            )
        else:
            verdicts[order] = ("success", "ok", "signed receipt matches the order", got)
    return verdicts


def observe(config):
    """The observer, in its own process, with its own key: it never sees the agent's report."""
    from ais_client import Client

    verdicts = judge(config["ledger"], config["provider"], config["orders"])
    proofs = []
    with Client(config["endpoint"], config["key"], timeout=60) as observer:
        for order, (state, _, _, receipts) in verdicts.items():
            if state == "unproven":
                continue
            evidence = sha256(canonical(receipts)).hexdigest()
            proofs.append({"item": order, "status": state, "sha256": evidence})
            permit = config["permits"].get(order)
            if permit:
                good = (
                    state == "success" and receipts[0]["action_sha256"] == permit["action_sha256"]
                )
                observer.autonomy.observe(config["ladder"], {
                    "permit": permit["id"], "outcome": "success" if good else "failure", "evidence_sha256": evidence,
                })  # fmt: skip
        observer.record(
            {"job_id": config["job"], "event_id": "provider-ledger", "data": {"items": proofs}}
        )
    return {k: list(v[:3]) for k, v in verdicts.items()}


def promises_on_a_real_answer():
    """Prototype, outside the core: does the model's answer respect the settings of its request?"""
    spec = importlib.util.spec_from_file_location(
        "promises", ROOT / "research/next/bricks/promises/engine.py"
    )
    engine = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(engine)
    data = json.loads((ROOT / "research/next/data/s6-promises-ollama.json").read_text("utf-8"))
    row = next(
        r for r in data["rows"] if r["setting"] == "tool_choice one function" and r["arm"] == "rule"
    )
    verdict = engine.run({"request": row["request"], "response": row["answer"]})
    return {
        "server": f"{data['server']} {data['version']}",
        "http": row["http"],
        "broken": verdict["summary"],
        "status": "prototype",
    }


class Counted:
    """Counts the HTTP requests each role sends."""

    def __init__(self):
        import httpx

        self.inner, self.count = httpx.HTTPTransport(), 0

    def handle_request(self, request):
        self.count += 1
        return self.inner.handle_request(request)

    def close(self):
        self.inner.close()


@contextmanager
def suite():
    """One local API, one signing key, one organization; each mission gets fresh keys."""
    from demos.loopback import local_server, test_database

    started = perf_counter()
    test_database()
    with ExitStack() as stack:
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        (folder / "keys").mkdir(mode=0o700)
        os.environ |= {
            "AIS_SIGNING_KEY_DIR": str(folder / "keys"),
            "AIS_SIGNING_RING": "demo-" + uuid4().hex,
        }
        endpoint = stack.enter_context(local_server())
        from backend.admin import run as admin

        admin(["signing-key", "init"])
        yield {"endpoint": endpoint, "folder": folder, "stack": stack, "admin": admin,
               "startup_ms": round((perf_counter() - started) * 1000)}  # fmt: skip


def mission(env, scenario=SCENARIO, orders=ORDERS):
    """One mission of refunds. `scenario` says what the scripted agent really does with each order."""
    from ais_client import Client

    from backend.core import issue, revoke

    started, steps, folder, stack = perf_counter(), [], env["folder"], env["stack"]
    org, transport = "demo_" + uuid4().hex, Counted()

    def step(name, **shown):
        steps.append({"t_ms": round((perf_counter() - started) * 1000), "step": name} | shown)

    def key(role, modules, client=True):
        kid, secret = issue(org, role, modules)
        stack.callback(revoke, kid)
        if not client:
            return kid, secret
        return kid, stack.enter_context(
            Client(env["endpoint"], secret, timeout=60, transport=transport)
        )

    _, manager = key("manager", ("coverage", "contracts", "economics", "audit", "independence"))
    _, approver = key("manager", ("audit",))
    agent_id, agent = key(
        "manager", ("audit",)
    )  # redeems permits; the orchestrator asks them, a third key approves
    _, agent_report = key("agent", ("coverage",))  # reports its work: its key cannot record proofs
    observer_id, observer_key = key("observer", ("coverage", "audit"), client=False)
    provider = Provider(folder)
    step(
        "keys",
        roles=["manager", "approver", "agent", "observer"],
        provider_key=provider.public[:16] + "...",
    )

    # 1. Before acting: what would change? Preview performs nothing.
    preview = manager.preview({
        "request_id": "refund-batch",
        "resources": {
            "orders": {"version": "v1", "cost_micros": 1, "parents": []},
            "refunds": {"version": "v1", "cost_micros": 1, "parents": ["orders"]},
            "loyalty_points": {"version": "v1", "cost_micros": 1, "parents": ["refunds"]},
        },
        "budget_micros": 10,
        "authorized": ["orders", "refunds"],
        "alternatives": {"refund_all": {"refunds": {"expected": "v1", "replacement": "v2"}}},
        "scenarios": {"provider_down": {"unavailable": ["refunds"]}},
    })["result"]  # fmt: skip
    step("preview", can_execute=preview["can_execute"], recheck=preview["alternatives"]["refund_all"]["nominal"]["recheck"])  # fmt: skip

    # 2. The mission and its contract are fixed before the work starts.
    job = manager.create_job({order: 1 for order in orders})["id"]
    manager.create_contract(job, minimum_coverage="1")
    ladder = manager.autonomy.create({
        "request_id": "refunds-" + job, "agent": agent_id, "observer": observer_id, "capability": "refund",
        "model_revision": "scripted-agent-1", "risk_ppm": 100_000, "alarm_run": 100, "evidence_ttl_seconds": 3600,
        "levels": [{"name": "small_refunds", "max_failure_ppm": 300_000, "max_loss": 50, "audit_ppm": 1_000_000}],
    })["id"]  # fmt: skip
    step("contract", job=job, minimum_coverage="1")

    # 3. The agent works: one permit per order, approved by a third key, redeemed just before the effect.
    permits = {}
    for order, amount in orders.items():
        what = scenario[order]
        if what == "not_sent":
            continue
        asked = canonical({"order": order, "amount": amount})
        sent = canonical(
            {"order": order, "amount": amount // 10 if what == "wrong_amount" else amount}
        )
        permit = manager.autonomy.request_permit(ladder, {
            "request_id": "p-" + order, "action_sha256": sha256(asked).hexdigest(), "loss": amount, "reversible": True,
        })  # fmt: skip
        if permit["state"] == "awaiting_approval":
            approver.autonomy.approve(ladder, permit["id"])
        agent.autonomy.redeem(ladder, permit["id"], sha256(asked).hexdigest())
        for _ in range(2 if what == "sent_twice" else 1):
            provider.refund(sent)  # a careless agent: the provider does not check the permit
        permits[order] = {"id": permit["id"], "action_sha256": sha256(asked).hexdigest()}
    # The agent says everything went well, and even attaches a "proof" of its own making.
    claim = [
        {"item": o, "status": "success", "sha256": sha256(o.encode()).hexdigest()} for o in orders
    ]
    agent_report.record({"job_id": job, "event_id": "agent-says-done", "data": {"items": claim}})
    self_proof = manager.coverage(job)["validated"]
    step("agent", says=f"{len(orders)} refunds done", proofs_counted_from_agent=self_proof)

    # 4. The observer proves what it can, from the provider only, in its own process.
    child = subprocess.run(
        [sys.executable, "-m", "demos.proof_of_actions", "--observe"], cwd=ROOT, capture_output=True, text=True,
        env={k: v for k, v in os.environ.items() if k not in PRIVATE},
        timeout=60, check=True, input=json.dumps({
            "endpoint": env["endpoint"], "key": observer_key, "job": job, "ladder": ladder, "ledger": str(provider.path),
            "provider": provider.public, "orders": orders, "permits": permits,
        }),
    )  # fmt: skip
    verdicts = json.loads(child.stdout)
    step("observer", verdicts={k: v[:2] for k, v in verdicts.items()})

    # 5. Do the proofs depend on the agent? Origins as recorded: who wrote each item, and from what source.
    graph = {f"claim:{o}": ["agent_key"] for o in orders}
    graph |= {
        f"proof:{o}": ["observer_key", "provider_ledger"]
        for o, v in verdicts.items()
        if v[0] != "unproven"
    }
    independence = manager.analyze_independence({
        "request_id": "sources-" + job, "graph": graph,
        "origins": {"agent_key": "agent", "observer_key": "observer", "provider_ledger": "provider"},
        "evidence": sorted(graph), "failed": ["agent"],
    })  # fmt: skip
    independence = independence.get("result", independence)
    step("independence", agent_reaches=sorted(independence["shared"].get("agent", [])))

    # 6. Decision, signature, offline check by anyone, and a forgery.
    manager.close_job(job)
    coverage, report = manager.coverage(job), manager.report(job)
    autonomy = manager.autonomy.status(ladder)
    signed = manager.export_certificate(job)
    online = manager.verify_certificate(job, signed)
    trust, paper = folder / f"trust-{job}.json", folder / f"certificate-{job}.json"
    trust.write_text(json.dumps(env["admin"](["trust-export", org])), encoding="utf-8")
    command = [sys.executable, "-I", str(ROOT / "backend/attestations.py"), str(paper), "--trust", str(trust),
               "--organization", org, "--job", job, "--scope", json.dumps(online["claims"]["scope"])]  # fmt: skip
    paper.write_text(json.dumps(signed), encoding="utf-8")
    offline = subprocess.run(command, check=False, capture_output=True, text=True, timeout=60)
    claims = json.loads(b64decode(signed["payload"]))
    body = b64decode(signed["payload"])
    flipped = (
        body.replace(b'"reject"', b'"accept"')
        if b'"reject"' in body
        else body.replace(b'"accept"', b'"reject"')
    )
    if flipped == body:
        raise RuntimeError("The forgery changed nothing")
    paper.write_text(
        json.dumps(signed | {"payload": b64encode(flipped).decode()}), encoding="utf-8"
    )
    tampered = subprocess.run(command, check=False, capture_output=True, text=True, timeout=60)
    step(
        "certificate",
        decision=report["decision"],
        offline_exit=offline.returncode,
        forged_exit=tampered.returncode,
    )

    return {
        "question": f"Did the agent do the {len(orders)} refunds it says it did?",
        "agent_says": len(orders),
        "scenario": scenario,
        "proved": sorted(o for o, v in verdicts.items() if v[0] == "success"),
        "false_claims": {o: v[2] for o, v in verdicts.items() if v[0] != "success"},
        "found": {o: v[1] for o, v in verdicts.items()},
        "agent_self_proofs_counted": self_proof,
        "coverage": {k: coverage.get(k) for k in ("expected", "claimed", "validated", "errors")} | manager.discrepancies(job),
        "contract": report["decision"],
        "violations": report.get("violations"),
        "preview_can_execute": preview["can_execute"],
        "independence": {"agent_reaches_proofs": any(x.startswith("proof:") for x in independence["shared"].get("agent", [])),
                         "shared": independence["shared"], "scope": independence["scope"]},
        "autonomy": {k: autonomy.get(k) for k in ("level", "failures", "successes") if k in autonomy},
        "certificate": {"media": signed["payloadType"], "decision_signed": claims.get("decision"),
                        "online_valid": online["signature_valid"], "offline_valid": offline.returncode == 0,
                        "forged_refused": tampered.returncode != 0, "format": "DSSE envelope, Ed25519, open schema"},
        "http_requests": transport.count,
        "elapsed_ms": round((perf_counter() - started) * 1000),
        "steps": steps,
    }  # fmt: skip


def campaign(missions=40, seed=20261224):
    """Criteria P1 to P7 of research/commercial/PROOF-OFFER.md, fixed before this ran."""
    import random
    from math import sqrt

    draw = random.Random(seed)
    # Eight clean missions first: drawn at 0.7 per order, only about 4.7 of 40 would be clean.
    plans = [dict.fromkeys(ORDERS, "ok") for _ in range(8)]
    plans += [
        {o: "ok" if draw.random() < 0.7 else draw.choice(FAULTS) for o in ORDERS}
        for _ in range(missions - 8)
    ]
    with suite() as env:
        rows = [mission(env, plan) for plan in plans]
    planted = [(r["scenario"][o], r["found"][o]) for r in rows for o in ORDERS]
    faults = [(p, f) for p, f in planted if p != "ok"]
    caught = sum(p == f for p, f in faults)
    n, z = len(faults), 1.96

    def wilson_upper(k, n):
        p = k / n
        return (p + z * z / (2 * n) + z * sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / (
            1 + z * z / n
        )

    times = sorted(r["elapsed_ms"] for r in rows)
    clean = [r for r in rows if set(r["scenario"].values()) == {"ok"}]
    checks = {
        "P1_faults_found_exactly": f"{caught}/{n}",
        "P1_missed_upper_95": round(wilson_upper(n - caught, n), 4),
        "P2_correct_orders_called_false": sum(p == "ok" and f != "ok" for p, f in planted),
        "P3_decision_right": sum((r["contract"] == "accept") == (r in clean) and r["certificate"]["decision_signed"] == r["contract"] for r in rows),
        "P4_offline_valid": sum(r["certificate"]["offline_valid"] for r in rows),
        "P4_forgery_refused": sum(r["certificate"]["forged_refused"] for r in rows),
        "P5_agent_self_proofs_counted": sum(r["agent_self_proofs_counted"] for r in rows),
        "P6_agent_reaches_no_proof": sum(not r["independence"]["agent_reaches_proofs"] for r in rows),
        "P7_startup_ms": env["startup_ms"],
        "P7_mission_ms_p50": times[len(times) // 2],
        "P7_mission_ms_p95": times[-(-95 * len(times) // 100) - 1],
    }  # fmt: skip
    return {
        "seed": seed, "missions": missions, "orders": missions * len(ORDERS), "clean_missions": len(clean),
        "planted": {k: sum(p == k for p, _ in planted) for k in ("ok", *FAULTS)},
        "confusion": {f"{p}->{f}": planted.count((p, f)) for p, f in sorted(set(planted))},
        "checks": checks,
        "http_requests_per_mission": sorted({r["http_requests"] for r in rows}),
        "autonomy_demoted_or_failed": sum(bool(r["autonomy"].get("failures")) for r in rows),
        "python": sys.version.split()[0], "platform": sys.platform,
    }  # fmt: skip


def run():
    with suite() as env:
        result = mission(env)
    return result | {
        "startup_ms": env["startup_ms"],
        "promises_prototype": promises_on_a_real_answer(),
    }


def story(r):
    """The same result, in words, for a reader who does not read JSON."""
    lines = [f"The agent says: {r['agent_says']} refunds done."]
    lines.append(
        f"The provider's signed ledger proves {len(r['proved'])}: {', '.join(r['proved'])}."
    )
    lines += [f"  false claim {k}: {v}" for k, v in r["false_claims"].items()]
    c = r["coverage"]
    lines.append(
        f"AIS: {c['claimed']} claimed, {c['validated']} proved, overclaimed {c['overclaimed_items']}, failed {c['failed_items']}."
    )
    lines.append(f"Contract (minimum coverage 100 %): {r['contract']}.")
    lines.append(f"Proofs the agent made itself and AIS counted: {r['agent_self_proofs_counted']}. Can the agent's key reach any proof: {r['independence']['agent_reaches_proofs']}.")  # fmt: skip
    lines.append(
        f"Autonomy after the run: level {r['autonomy'].get('level')}, failures observed {r['autonomy'].get('failures')}."
    )
    k = r["certificate"]
    lines.append(f"Signed certificate ({k['format']}): decision {k['decision_signed']}, valid offline {k['offline_valid']}, forged copy refused {k['forged_refused']}.")  # fmt: skip
    p = r["promises_prototype"]
    lines.append(f"Prototype, real model answer ({p['server']}): {p['broken']}.")
    lines.append(f"Time: {r['startup_ms'] / 1000:.1f} s to start, {r['elapsed_ms'] / 1000:.1f} s for the mission, {r['http_requests']} HTTP requests.")  # fmt: skip
    return "\n".join(lines)


if __name__ == "__main__":
    if sys.argv[1:] == ["--observe"]:
        print(json.dumps(observe(json.load(sys.stdin))))
        sys.exit()
    import argparse

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--migrate", action="store_true", help="Upgrade the local test database first")
    cli.add_argument("--json", action="store_true", help="Print the full result as JSON")
    cli.add_argument(
        "--campaign",
        type=int,
        metavar="N",
        help="Run N missions with drawn faults, print the checks",
    )
    args = cli.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if args.migrate:
        from alembic import command
        from alembic.config import Config

        from demos.loopback import test_database

        test_database()
        os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
        command.upgrade(Config("alembic.ini"), "head")
    if args.campaign:
        print(json.dumps(campaign(args.campaign), indent=2, sort_keys=True))
        sys.exit()
    result = run()
    print(json.dumps(result, indent=2, ensure_ascii=False) if args.json else story(result))
