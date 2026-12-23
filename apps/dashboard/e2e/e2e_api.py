"""Portal E2E: real FastAPI API + PostgreSQL + Next standalone, as an external developer would use them.

Prerequisite: `npm run build -w apps/dashboard` (the script copies `.next/static` into the standalone
folder). Run from the repository root: .venv/Scripts/python.exe apps/dashboard/e2e/e2e_api.py
Creates isolated test accounts. Never prints keys, session tokens or the database URL.
"""

import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid

ROOT = pathlib.Path(__file__).resolve().parents[3]
os.chdir(ROOT)
url_file = ROOT / ".local" / "url"
os.environ.setdefault("DATABASE_URL", url_file.read_text().strip() if url_file.exists() else "")
if not os.environ["DATABASE_URL"]:
    raise SystemExit("DATABASE_URL missing (or .local/url)")
API, WEB = "http://127.0.0.1:8766", "http://127.0.0.1:3766"
STANDALONE = ROOT / "apps/dashboard/.next/standalone/apps/dashboard"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def call(method, path, body=None, key=None, session=None, headers=None):
    headers = {"Content-Type": "application/json", **(headers or {})}
    if key:
        headers["X-API-Key"] = key
    if session:
        headers["Authorization"] = "Bearer " + session
    req = urllib.request.Request(
        API + "/v1/" + path,
        method=method,
        headers=headers,
        data=None if body is None else json.dumps(body).encode(),
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def ok(method, path, body=None, **auth):
    status, data = call(method, path, body, **auth)
    assert status == 200, (method, path, status, data)
    return data


def page(path, session=None, org=None):
    headers = {}
    if session:
        headers["Cookie"] = f"ais_session={session}; ais_org={org}"
    opener = urllib.request.build_opener(NoRedirect)
    try:
        with opener.open(urllib.request.Request(WEB + path, headers=headers), timeout=30) as r:
            return r.status, r.read().decode(), None
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(), e.headers.get("location")


def text(html):
    html = re.sub(r"<script.*?</script>", " ", html, flags=re.DOTALL)
    return (
        re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))
        .replace("&#x27;", "'")
        .replace("&amp;", "&")
    )


def wait(url):
    for _ in range(80):
        try:
            urllib.request.urlopen(url, timeout=2)
            return
        except urllib.error.HTTPError:
            return
        except OSError:
            time.sleep(0.5)
    raise SystemExit("timeout " + url)


def developer(name):
    email = f"e2e-{uuid.uuid4().hex[:10]}@example.test"
    out = ok(
        "POST",
        "account/signup",
        {"email": email, "password": "e2e portal passphrase", "organization": name},
    )
    ok("POST", "account/verify-email", {"token": out["email_verification"]["token"]})
    return email, out["session_token"], out["organization"]["id"]


def main():
    if not STANDALONE.exists():
        raise SystemExit("Build first: npm run build -w apps/dashboard")
    shutil.copytree(
        ROOT / "apps/dashboard/.next/static", STANDALONE / ".next/static", dirs_exist_ok=True
    )
    api = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "backend.main:app",
            "--port",
            "8766",
            "--host",
            "127.0.0.1",
            "--no-access-log",
        ],
        env={**os.environ, "AIS_DEV_MODE": "1"},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    web = subprocess.Popen(
        ["node", str(STANDALONE / "server.js")],
        env={
            **os.environ,
            "AIS_API_URL": API,
            "AIS_PORTAL_INSECURE_COOKIES": "1",
            "PORT": "3766",
            "HOSTNAME": "127.0.0.1",
        },
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        wait(API + "/v1/health")
        wait(WEB + "/")
        email, session, org = developer("E2E Labs")
        _, other_session, other_org = developer("Other Co")
        modules = [
            "coverage",
            "contracts",
            "economics",
            "failures",
            "datasets",
            "transfers",
            "experiments",
            "knowledge",
        ]
        keys = {
            role: ok(
                "POST",
                f"orgs/{org}/api-keys",
                {"name": role, "role": role, "modules": modules},
                session=session,
            )["key"]
            for role in ("manager", "agent", "observer")
        }
        m, a, o = keys["manager"], keys["agent"], keys["observer"]

        job = ok(
            "POST",
            "jobs",
            {
                "name": "Invoice run (test)",
                "items": {f"inv-{i:03}": 1 for i in range(100)},
                "critical": ["inv-099"],
            },
            key=m,
        )["id"]
        ok("POST", "contracts", {"job_id": job, "minimum_coverage": "0.5"}, key=m)

        def items(n):
            return [
                {"item": f"inv-{i:03}", "status": "success", "sha256": "e" * 64, "format": "json"}
                for i in range(n)
            ]

        ok(
            "POST",
            "events",
            {"job_id": job, "event_id": "claim", "data": {"items": items(100)}},
            key=a,
        )
        ok(
            "POST",
            "events",
            {"job_id": job, "event_id": "attest", "data": {"items": items(90)}},
            key=o,
        )
        charges = [
            {
                "charge_id": str(i),
                "amount_micros": amount,
                "category": cat,
                "basis": "billed",
                "attempt": str(i % 3),
                "model": "m1" if i < 3 else "m2",
                "outcome": "failed" if i == 3 else "success",
            }
            for i, (cat, amount) in enumerate(
                [
                    ("model", 12500000),
                    ("tool", 4200000),
                    ("infra", 2400000),
                    ("model", 5100000),
                    ("human", 10000000),
                ]
            )
        ]
        ok(
            "POST",
            "events",
            {"job_id": job, "event_id": "bill", "data": {"charges": charges}},
            key=o,
        )
        ok("POST", f"jobs/{job}/close", key=m)

        stat = ok(
            "POST",
            "jobs",
            {"name": "Sampled audit (test)", "items": {f"doc-{i:03}": 1 for i in range(300)}},
            key=m,
        )["id"]
        ok(
            "POST",
            "contracts",
            {
                "job_id": stat,
                "minimum_coverage": "0.95",
                "certification": {"mode": "statistical", "risk_limit": "0.05"},
            },
            key=m,
        )
        order = ok("POST", f"contracts/{stat}/audit/start", key=m)["next_items"]
        proof = [{"item": i, "status": "success", "sha256": "f" * 64} for i in order[:5]]
        ok(
            "POST",
            "events",
            {"job_id": stat, "event_id": "audit-1", "data": {"items": proof}},
            key=o,
        )

        ok(
            "POST",
            "failures",
            {
                "task": "scanned pdf",
                "environment": "linux",
                "model": "m1",
                "method": "ocr",
                "cause": "empty text layer",
            },
            key=m,
        )
        dataset = ok(
            "POST",
            "datasets/register",
            {
                "content_b64": "YWJj",
                "source": "crm-export",
                "license": "MIT",
                "personal_data": False,
            },
            key=m,
        )["id"]
        knowledge = ok(
            "POST",
            "knowledge",
            {"source": "pricing-page", "version": "v1", "ttl_seconds": 3600},
            key=m,
        )["id"]

        # D-07: a member session may run manager actions only, and only with the explicit header.
        console = {"X-AIS-Organization": org}
        manage = {**console, "X-AIS-Console-Action": "manager"}
        no_header = call(
            "POST", "jobs", {"name": "x", "items": {"a": 1}}, session=session, headers=console
        )[0]
        by_session = call(
            "POST",
            "jobs",
            {"name": "Console mission (test)", "items": {"c-1": 1, "c-2": 1}},
            session=session,
            headers=manage,
        )
        agent_event = call(
            "POST",
            "events",
            {"job_id": job, "event_id": "forged", "data": {"items": ["inv-000"]}},
            session=session,
            headers=manage,
        )[0]
        other_member = call(
            "POST", "jobs", {"name": "x", "items": {"a": 1}}, session=other_session, headers=manage
        )[0]

        res = {
            p: page(p, session=session, org=org)
            for p in [
                "/app",
                "/app/missions",
                f"/app/missions/{job}",
                f"/app/missions/{stat}",
                "/app/failures",
                "/app/datasets",
                f"/app/datasets/{dataset}",
                f"/app/knowledge/{knowledge}",
                "/app/keys",
                "/app/members",
                "/app/billing",
                "/app/unknown-product",
            ]
        }
        t = {p: text(v[1]) for p, v in res.items()}
        anonymous = page("/app")
        foreign = text(page(f"/app/missions/{job}", session=other_session, org=org)[1])
        cross = text(page(f"/app/missions/{job}", session=other_session, org=other_org)[1])
        public = {p: page(p) for p in ["/", "/products", "/missions", "/docs", "/signup", "/login"]}
        html = "".join(v[1] for v in res.values())
        detail, sampled = t[f"/app/missions/{job}"], t[f"/app/missions/{stat}"]
        checks = {
            "landing offers the live mission": "Infrastructure for" in text(public["/"][1])
            and "/v1/verify/{id}/finalize" in public["/"][1],
            "catalog lists 8 modules": all(
                n in text(public["/products"][1])
                for n in (
                    "Agent Coverage",
                    "Agent Contract",
                    "Agent Economics",
                    "FailureBank",
                    "Dataset Passport",
                    "Agent Transfer",
                    "Experiment Vault",
                    "Knowledge Expiration",
                )
            ),
            "public pages 200": all(v[0] == 200 for v in public.values()),
            "anonymous console redirects to login": anonymous[0] in (303, 307, 308)
            or "Sign in" in text(anonymous[1]),
            "overview shows org and usage": "E2E Labs" in t["/app"] and "This month" in t["/app"],
            "missions list": "Invoice run (test)" in t["/app/missions"]
            and "90 / 100" in t["/app/missions"],
            "missions badges": "10 unproven" in t["/app/missions"]
            and "1 critical missing" in t["/app/missions"],
            "mission detail rejected": "Rejected" in detail
            and "Critical obligation without proof" in detail,
            "mission detail costs": "34.20" in detail and "5.10" in detail,
            "mission exhaustive label": "exhaustive (every item needs its own proof)" in detail,
            "statistical panel": "Statistical certification (sample audit)" in sampled
            and "5 / 300" in sampled,
            "failures list": "scanned pdf" in t["/app/failures"],
            "dataset detail": "Passport" in t[f"/app/datasets/{dataset}"]
            and "crm-export" in t[f"/app/datasets/{dataset}"],
            "knowledge detail": "usable" in t[f"/app/knowledge/{knowledge}"]
            and "History" in t[f"/app/knowledge/{knowledge}"],
            "keys listed without secrets": t["/app/keys"].count("Active") == 3,
            "members": email in t["/app/members"] and "owner" in t["/app/members"],
            "billing": "Usage & billing" in t["/app/billing"] and "missions" in t["/app/billing"],
            "unknown product 404": res["/app/unknown-product"][0] == 404,
            "forged org cookie reads nothing": "Invoice run (test)" not in foreign,
            "other org sees nothing": "Mission not found in this organization." in cross,
            "console write needs explicit header": no_header == 403,
            "console manager action allowed": by_session[0] == 200
            and "Console mission (test)" in t["/app/missions"],
            "console cannot forge agent/observer events": agent_event == 403,
            "console write refused for non-member": other_member in (401, 403),
            "no secret in HTML": all(s not in html for s in (session, other_session, m, a, o)),
        }
        for name, passed in checks.items():
            print("OK  " if passed else "FAIL", name)
        return 0 if all(checks.values()) else 1
    finally:
        for proc in (web, api):
            proc.terminate()
            proc.wait()


if __name__ == "__main__":
    raise SystemExit(main())
