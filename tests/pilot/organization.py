"""One organization of the private pilot, in its own container, with one process per agent.

    AIS_API_URL=https://api.pilot.localhost python -m tests.pilot.organization atlas boreal

Its agents, reviewer and observer hold different API keys and share nothing but AIS and the organization's own
folder. The other organization runs in another container. The two exchange files through /letters, as partners do
by e-mail: public keys, certificates and identifiers, never a secret.

The agents are programs, not language models: what is tested is what AIS does with them when they work at the
same time, make mistakes, die, or belong to somebody else.
"""

import json
import multiprocessing as mp
import os
import random
import secrets
import subprocess
import sys
import time
from collections import Counter
from hashlib import sha256
from pathlib import Path
from queue import Empty

from ais_client import AccountClient, APIError, Client
from ais_client.federation import Issuer
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

URL = os.environ["AIS_API_URL"]
LETTERS = Path("/letters")
OFFICE = Path("/tmp/office")
MODULES = ["sync", "verify", "audit", "knowledge", "failures", "economics", "coverage"]
TASKS = 12
PATIENCE = 180


def patiently(function, *args, **kwargs):
    """What a well-behaved client does: wait when AIS says 429, never hide another answer."""
    end = time.monotonic() + PATIENCE
    while True:
        try:
            return function(*args, **kwargs)
        except APIError as exc:
            if exc.status != 429 or exc.code == "quota_exceeded" or time.monotonic() > end:
                raise
            time.sleep(random.uniform(0.3, 1.2))


def post(name, content):
    draft = LETTERS / (name + ".draft")
    draft.write_text(json.dumps(content))
    draft.replace(LETTERS / name)


def receive(name):
    end = time.monotonic() + PATIENCE
    while not (LETTERS / name).exists():
        if time.monotonic() > end:
            raise SystemExit(f"no letter {name}")
        time.sleep(0.2)
    return json.loads((LETTERS / name).read_text())


def order(org, n):
    """The work of one task: a list of parcels to add up."""
    draw = random.Random(f"{org}-{n}")
    return [draw.randint(1, 900) for _ in range(200)]


def answer(org, n):
    return json.dumps({"task": n, "total_kg": sum(order(org, n))}).encode()


class Mcp:
    """The same agent work, through the MCP server a coding assistant would start."""

    def __init__(self, key):
        env = os.environ | {"AIS_API_URL": URL, "AIS_API_KEY": key}
        self.process = subprocess.Popen(
            [sys.executable, "-m", "ais_client.mcp"],
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        self.count = 0

    def __call__(self, op, *, request_id, **fields):
        self.count += 1
        params = {"name": "ais_sync_" + op, "arguments": {"request_id": request_id, **fields}}
        message = {"jsonrpc": "2.0", "id": self.count, "method": "tools/call", "params": params}
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()
        result = json.loads(self.process.stdout.readline())["result"]
        text = result["content"][0]["text"]
        if result["isError"]:
            for status in (404, 409, 429):
                if str(status) in text:
                    raise APIError(status, text)
            raise RuntimeError(text)
        return json.loads(text)


def agent(org, name, key, workspace, queue):
    """Claim, work, write in the shared ledger under a reservation, submit, ask for a review."""
    client = Client(URL, key, timeout=60)
    sync = Mcp(key) if name == "mcp" else client.sync
    done = 0
    while True:
        tasks = patiently(client.sync_tasks, workspace)["tasks"]
        if all(t["state"] == "reviewed" for t in tasks):
            break
        random.shuffle(tasks)
        for task in tasks:
            if task["state"] == "reviewed" or task["state"] in (
                "submitted",
                "in_review",
                "rejected",
            ):
                continue
            if task["lease_active"]:
                continue
            place = {"workspace": workspace, "task": task["task"], "revision": task["revision"]}
            try:
                lease = patiently(
                    sync,
                    "claim_task",
                    request_id=secrets.token_hex(8),
                    **place,
                    lease_seconds=8 if name == "fragile" else 60,
                )
            except APIError as exc:
                if exc.status != 409:
                    raise
                queue.put(("refused_claim", name))
                continue
            queue.put(("claimed", name, task["task"], task["revision"], lease["epoch"]))
            if name == "fragile":
                queue.close()
                queue.join_thread()
                os._exit(9)  # dies with the task in hand
            n = int(task["task"][1:])
            result = answer(org, n)
            if name == "careless" and task["revision"] == 1:
                result = result.replace(b'"total_kg": ', b'"total_kg": 1')  # a wrong figure
            digest = sha256(result).hexdigest()
            (OFFICE / digest).write_bytes(result)
            ledger(sync, workspace, name, queue)
            fence = place | {"epoch": lease["epoch"]}
            try:
                patiently(
                    sync,
                    "submit_result",
                    request_id=secrets.token_hex(8),
                    **fence,
                    result_sha256=digest,
                )
            except APIError as exc:
                if exc.status != 409:
                    raise
                queue.put(("lease_lost", name))  # too slow: the task belongs to somebody else
                continue
            patiently(sync, "request_review", request_id=secrets.token_hex(8), **fence)
            done += 1
        time.sleep(0.3)
    queue.put(("finished", name, done))


def ledger(sync, workspace, name, queue):
    """A file two agents would corrupt if they wrote at once: read, wait, write one more."""
    while True:
        try:
            held = patiently(
                sync,
                "reserve",
                request_id=secrets.token_hex(8),
                workspace=workspace,
                resources=["office/ledger"],
                lease_seconds=5 if isinstance(sync, Mcp) else 60,
            )
            break
        except APIError as exc:
            if exc.status != 409:
                raise
            queue.put(("waited_for_ledger", name))
            time.sleep(random.uniform(0.1, 0.4))
    path = OFFICE / "ledger"
    count = int(path.read_text())
    time.sleep(0.15)
    path.write_text(str(count + 1))
    queue.put(("wrote", name))
    epoch = held["held"][0]["epoch"]
    release = {"resources": ["office/ledger"], "epochs": {"office/ledger": epoch}}
    if isinstance(sync, Mcp):
        return  # this agent forgets to release: the others wait until the reservation expires
    patiently(sync, "release", request_id=secrets.token_hex(8), workspace=workspace, **release)


def desk(org, keys, workspace, queue):
    """Manager, observer and reviewer. The observer recomputes each result, the reviewer follows the certificate."""
    manager, observer, reviewer = (
        Client(URL, keys[r][1], timeout=60) for r in ("manager", "observer", "reviewer")
    )
    jobs, certificate = [], None
    cohort = dict.fromkeys(
        (
            "task",
            "model_version",
            "tools_version",
            "environment",
            "protocol",
            "period",
            "success_rule",
        ),
        "v1",
    ) | {"method": "adding"}
    while True:
        tasks = patiently(manager.sync_tasks, workspace)["tasks"]
        if all(t["state"] == "reviewed" for t in tasks):
            break
        for task in tasks:
            name, digest = task["task"], task.get("result_sha256")
            if task["state"] != "in_review":
                continue
            job = patiently(
                manager.verify.prepare,
                {
                    "request_id": f"{name}-{task['revision']}-{task['epoch']}",
                    "revision": f"r{task['revision']}",
                    "observer": keys["observer"][0],
                    "criterion_sha256": sha256(
                        b"the total equals the sum of the parcels"
                    ).hexdigest(),
                    "artifacts": {"total.json": digest},
                    "critical": ["total.json"],
                },
            )
            good = (OFFICE / digest).read_bytes() == answer(org, int(name[1:]))
            item = {
                "item": "total.json",
                "status": "success" if good else "failed",
                "sha256": digest,
            }
            patiently(
                observer.verify.observe,
                {
                    "job_id": job["id"],
                    "scope": job["scope"],
                    "event_id": name,
                    "data": {"items": [item]},
                },
            )
            attempt = f"{name}-{task['revision']}-{task['epoch']}"
            patiently(observer.failures.observe_attempt, cohort, attempt, not good)
            decision = patiently(manager.verify.finalize, job["id"])["decision"]
            queue.put(("decision", good, decision))
            fence = {k: task[k] for k in ("task", "revision", "epoch")} | {"workspace": workspace}
            verdict = "approve" if decision == "accept" else "reject"
            patiently(
                reviewer.sync,
                "review",
                request_id=secrets.token_hex(8),
                **fence,
                result_sha256=digest,
                verdict=verdict,
            )
            if decision == "accept":
                certificate = patiently(manager.verify.certificate, job["id"])
                jobs.append((job["id"], job["scope"], certificate))
            else:
                patiently(
                    manager.sync,
                    "revise_task",
                    request_id=secrets.token_hex(8),
                    workspace=workspace,
                    task=name,
                    revision=task["revision"],
                    input_sha256=task["input_sha256"],
                )
        time.sleep(0.3)
    queue.put(("jobs", jobs))


def open_account(org):
    """Two people: AIS refuses that whoever produces also observes or reviews."""
    people = {}
    for who in ("owner", "colleague"):
        email = f"{who}-{secrets.token_hex(4)}@{org}.example"
        person = AccountClient(URL, timeout=60)
        out = patiently(person.signup, email, secrets.token_urlsafe(24), org.title())
        people[who] = (person, email, out["organization"]["id"])
    owner, _, ident = people["owner"]
    colleague, guest, _ = people["colleague"]
    # The operator stands in for the mail provider.
    post(org + ".verify", [people["owner"][1], guest])
    receive(org + ".verified")
    patiently(owner.invite, ident, guest, "developer")
    post(org + ".invited", [guest, ident])
    code = receive(org + ".code")["code"]
    (LETTERS / (org + ".code")).unlink()
    patiently(colleague.accept_invitation, code)
    return owner, colleague, ident


def main(org, partner):
    checks, facts = {}, {}
    OFFICE.mkdir()
    (OFFICE / "ledger").write_text("0")
    owner, colleague, ident = open_account(org)
    names = ["steady", "careless", "fragile"] + (["mcp"] if org == "boreal" else ["swift"])
    keys = {}

    def key(person, name, role):
        out = patiently(person.create_api_key, ident, name=name, role=role, modules=MODULES)
        keys[name] = (out["id"], out["key"])

    key(owner, "manager", "manager")
    for name in names:
        key(owner, name, "agent")
    key(colleague, "observer", "observer")
    key(colleague, "reviewer", "reviewer")
    manager = Client(URL, keys["manager"][1], timeout=60)
    members = [keys[n][0] for n in (*names, "reviewer")]
    workspace = patiently(manager.sync, "create_workspace", request_id="ws", members=members)[
        "workspace"
    ]
    for n in range(TASKS):
        digest = sha256(json.dumps(order(org, n)).encode()).hexdigest()
        needs = [f"t{n - 6}"] if n >= 6 else []
        patiently(
            manager.sync,
            "add_task",
            request_id=f"add{n}",
            workspace=workspace,
            task=f"t{n}",
            input_sha256=digest,
            dependencies=needs,
        )

    started = time.monotonic()
    queue = mp.Queue()
    pool = [mp.Process(target=desk, args=(org, keys, workspace, queue))]
    pool += [mp.Process(target=agent, args=(org, n, keys[n][1], workspace, queue)) for n in names]
    for process in pool:
        process.start()
    log, ended = [], 0
    while ended < len(pool) - 1:  # everyone but the fragile one reports its end
        try:
            event = queue.get(timeout=10)
        except Empty:
            if any(p.exitcode not in (None, 0, 9) for p in pool):
                for p in pool:
                    p.kill()
                raise SystemExit("one process failed") from None
            continue
        log.append(event)
        ended += event[0] in ("jobs", "finished")
    for process in pool:
        process.join(30)
    facts["seconds"] = round(time.monotonic() - started, 1)
    claims = [e for e in log if e[0] == "claimed"]
    decisions = [e[1:] for e in log if e[0] == "decision"]
    jobs = next(e[1] for e in log if e[0] == "jobs")
    fragile = next(e for e in claims if e[1] == "fragile")
    tasks = patiently(manager.sync_tasks, workspace)["tasks"]
    facts |= {
        "agents": len(names),
        "claims": len(claims),
        "claims_refused_because_taken": sum(e[0] == "refused_claim" for e in log),
        "waits_for_the_ledger": sum(e[0] == "waited_for_ledger" for e in log),
        "leases_lost": sum(e[0] == "lease_lost" for e in log),
        "wrong_results": sum(not good for good, _ in decisions),
    }
    checks["every task reviewed"] = all(t["state"] == "reviewed" for t in tasks)
    checks["no lease given twice"] = len({e[2:] for e in claims}) == len(claims)
    checks["the dead agent's task was taken over"] = (
        any(e[2:4] == fragile[2:4] and e[4] > fragile[4] for e in claims)
        and [p.exitcode for p in pool].count(9) == 1
    )
    checks["every wrong result refused, every right one accepted"] = all(
        (decision == "accept") == good for good, decision in decisions
    ) and any(not good for good, _ in decisions)
    checks["accepted totals are right"] = all(
        (OFFICE / t["result_sha256"]).read_bytes() == answer(org, int(t["task"][1:])) for t in tasks
    )
    checks["no write lost in the shared ledger"] = int((OFFICE / "ledger").read_text()) == sum(
        e[0] == "wrote" for e in log
    )

    exchange(org, partner, owner, ident, manager, jobs, checks)
    intrude(org, partner, owner, ident, keys, manager, workspace, jobs, checks, facts)
    usage = patiently(owner.usage, ident)
    facts["usage"] = usage
    post(org + ".result", {"checks": checks, "facts": facts})
    return not all(checks.values())


def exchange(org, partner, owner, ident, manager, jobs, checks):
    """A certificate checked without AIS, then a signed statement that is later withdrawn."""
    from ais_client import verify

    job, scope, certificate = jobs[-1]
    issuer = Issuer(Ed25519PrivateKey.generate())
    report = json.dumps({"from": org, "accepted": len(jobs)}).encode()
    claim = issuer.claim(
        f"{org}/report",
        sha256(report).hexdigest(),
        schema="json",
        license="CC-BY-4.0",
        ttl_seconds=3600,
    )
    post(
        org + ".delivery",
        {
            "certificate": certificate,
            "registry": patiently(owner.trust, ident),
            "organization": ident,
            "job": job,
            "scope": scope,
            "issuer": issuer.root_key,
            "claim": claim,
            "report": report.decode(),
        },
    )
    theirs = receive(partner + ".delivery")
    registry = verify.Registry.model_validate(theirs["registry"])
    about = {
        "organization": theirs["organization"],
        "job_id": theirs["job"],
        "scope": theirs["scope"],
    }

    def accepted(document, **other):
        try:
            verify.verify(document, registry, **(about | other))
        except ValueError:
            return False
        return True

    checks["partner's certificate verified offline"] = accepted(theirs["certificate"])
    altered = json.loads(json.dumps(theirs["certificate"]))
    signature = altered["signatures"][0]["sig"]
    altered["signatures"][0]["sig"] = ("B" if signature[0] == "A" else "A") + signature[1:]
    checks["altered certificate refused"] = not accepted(altered)
    checks["certificate refused for another organization"] = not accepted(
        theirs["certificate"], organization=ident
    )

    subject = f"{partner}/report"
    patiently(
        manager.federation.trust,
        {"public_key": theirs["issuer"], "namespaces": [partner + "/"], "max_silence_seconds": 600},
    )
    forged = json.loads(json.dumps(theirs["claim"]))
    forged["body"]["content_sha256"] = "0" * 64
    try:
        out = patiently(manager.federation.append, [forged])
        checks["forged statement refused"] = not out.get("accepted")
    except APIError as exc:
        checks["forged statement refused"] = exc.status == 422
    patiently(manager.federation.append, [theirs["claim"]])
    found = patiently(manager.federation.resolve, subject)
    checks["partner's report matches its signed statement"] = (
        found["content_sha256"] == sha256(theirs["report"].encode()).hexdigest()
    )
    head = theirs["claim"]
    post(org + ".retraction", issuer.retract(_hash(claim), "superseded"))
    patiently(manager.federation.append, [receive(partner + ".retraction")])
    after = patiently(manager.federation.resolve, subject)
    checks["withdrawn statement no longer usable"] = (
        after.get("content_sha256") is None and head is not None
    )


def _hash(entry):
    from ais_client.federation import entry_hash

    return entry_hash(entry)


def intrude(org, partner, owner, ident, keys, manager, workspace, jobs, checks, facts):
    """Every role tries the partner's real identifiers. Nothing may open, and lists show only one's own."""
    own = patiently(manager.create_job, {"shelf": 1}, "stock count")["id"]
    mine = {
        "mission": own,
        "organization": ident,
        "workspace": workspace,
        "task": "t0",
        "jobs": [j[0] for j in jobs],
        "keys": [k[0] for k in keys.values()],
    }
    post(org + ".identifiers", mine)
    theirs = receive(partner + ".identifiers")
    space, job, target = theirs["workspace"], theirs["jobs"][0], theirs["organization"]
    sync = [
        {"op": "claim_task", "task": "t0", "revision": 1},
        {"op": "send_message", "text": "hello"},
        {"op": "reserve", "resources": ["office/ledger"]},
        {"op": "add_task", "task": "spy", "input_sha256": "0" * 64},
        {"op": "presence", "status": "active"},
    ]
    routes = [
        ("POST", "sync", {"request_id": "x" + str(i), "workspace": space, **c})
        for i, c in enumerate(sync)
    ]
    routes += [
        ("GET", f"sync/{space}/{x}", None)
        for x in ("tasks", "messages", "inbox", "members", "reservations", "tasks/t0")
    ]
    routes += [("GET", f"verify/{job}/status", None), ("GET", f"jobs/{job}/certificate", None)]
    routes += [("POST", f"verify/{job}/{x}", {}) for x in ("finalize", "certificate")]
    routes += [("GET", f"jobs/{job}/{x}", None) for x in ("coverage", "costs", "validate")]
    routes += [
        ("GET", f"jobs/{theirs['mission']}/{x}", None) for x in ("coverage", "costs", "replay")
    ]
    opened, tried, refusals = [], 0, Counter()
    for name, (_, key) in keys.items():
        client = Client(URL, key, timeout=60)
        for method, path, body in routes:
            tried += 1
            try:
                patiently(client._call, method, path, body)
                opened.append((name, method, path))
            except APIError as exc:
                refusals[exc.status] += 1
                if exc.status not in (403, 404, 405, 409, 422):
                    opened.append((name, method, path, exc.status))
    for path in ("", "/members", "/api-keys", "/usage", "/trust", "/credits", "/billing/preview"):
        tried += 1
        try:
            patiently(owner._call, "GET", f"orgs/{target}{path}")
            opened.append(("session", path))
        except APIError as exc:
            if exc.status not in (403, 404):
                opened.append(("session", path, exc.status))
    tried += 1
    try:
        patiently(owner._call, "DELETE", f"orgs/{target}/api-keys/{theirs['keys'][0]}")
        opened.append(("session", "revoke a key"))
    except APIError as exc:
        if exc.status not in (403, 404):
            opened.append(("session", "revoke a key", exc.status))
    facts["intrusions_tried"], facts["intrusions_opened"] = tried, opened
    facts["refusals"] = refusals
    checks["nothing of the partner opened"] = not opened
    seen = json.dumps([patiently(manager.list_jobs, 50), patiently(manager.compare)])
    checks["own mission listed, none of the partner's"] = own in seen and not any(
        j in seen for j in [theirs["mission"], *theirs["jobs"]]
    )
    post(org + ".done", True)
    receive(partner + ".done")
    still = patiently(manager.sync_tasks, workspace)["tasks"]
    checks["own work unchanged by the partner's attempts"] = {t["task"] for t in still} == {
        f"t{n}" for n in range(TASKS)
    }


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:]))
