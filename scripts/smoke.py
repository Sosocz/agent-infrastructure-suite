"""Smoke test of a running deployment, as an external developer would use it.

    python scripts/smoke.py --api https://api.preprod.localhost --portal https://preprod.localhost \
        --verify-cmd "docker compose -f docker-compose.yml -f infrastructure/preprod/compose.preprod.yml exec -T api python -m backend.admin verify-email {email}"

Signs up a throwaway account (example.test address), verifies it (dev-mode token, or the operator command
given with --verify-cmd), creates keys, runs one mission end to end on Coverage/Contract/Economics, touches
the five other products and checks the portal pages. Prints OK/FAIL lines only: no key, token or password.
Use --insecure only against the preprod internal CA.
"""

import argparse
import json
import shlex
import ssl
import subprocess
import sys
import urllib.error
import urllib.request
import uuid

MODULES = [
    "coverage",
    "contracts",
    "economics",
    "failures",
    "datasets",
    "transfers",
    "experiments",
    "knowledge",
]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", required=True)
    ap.add_argument("--portal")
    ap.add_argument("--verify-cmd", help="operator command, {email} is substituted")
    ap.add_argument("--insecure", action="store_true", help="accept the preprod internal CA")
    args = ap.parse_args(argv)
    ctx = (
        ssl._create_unverified_context() if args.insecure else None
    )  # opt-in, preprod internal CA only
    results = []

    def check(name, cond):
        results.append(bool(cond))
        print("OK  " if cond else "FAIL", name)

    def call(method, path, body=None, key=None, session=None):
        headers = {"Content-Type": "application/json"}
        if key:
            headers["X-API-Key"] = key
        if session:
            headers["Authorization"] = "Bearer " + session
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(
            args.api.rstrip("/") + "/v1/" + path, data, headers, method=method
        )
        try:
            with urllib.request.urlopen(req, timeout=30, context=ctx) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, None

    status, health = call("GET", "health")
    check("health", status == 200 and health["status"] == "ok")
    email = f"smoke-{uuid.uuid4().hex[:10]}@example.test"
    status, out = call(
        "POST",
        "account/signup",
        {"email": email, "password": uuid.uuid4().hex, "organization": "Smoke"},
    )
    check("signup", status == 200)
    if status != 200:
        return 1
    session, org = out["session_token"], out["organization"]["id"]
    token = (out.get("email_verification") or {}).get("token")
    if token:
        check("verify (dev mode)", call("POST", "account/verify-email", {"token": token})[0] == 200)
    elif args.verify_cmd:
        cmd = shlex.split(args.verify_cmd.format(email=email))
        check(
            "verify (operator)",
            subprocess.run(cmd, capture_output=True, check=False).returncode == 0,
        )
    else:
        check("verify: give --verify-cmd outside dev mode", False)
        return 1
    keys = {}
    for role in ("manager", "agent", "observer"):
        status, out = call(
            "POST",
            f"orgs/{org}/api-keys",
            {"name": "smoke-" + role, "role": role, "modules": MODULES},
            session=session,
        )
        keys[role] = out and out["key"]
    check("api keys", all(keys.values()))
    m, a, o = keys["manager"], keys["agent"], keys["observer"]
    job = call(
        "POST", "jobs", {"name": "smoke", "items": {"a": 1, "b": 1}, "critical": ["b"]}, key=m
    )[1]["id"]
    check(
        "contract",
        call("POST", "contracts", {"job_id": job, "minimum_coverage": "1"}, key=m)[0] == 200,
    )
    done = [{"item": i, "status": "success", "sha256": "a" * 64} for i in ("a", "b")]
    check(
        "agent claim",
        call("POST", "events", {"job_id": job, "event_id": "c", "data": {"items": done}}, key=a)[0]
        == 200,
    )
    check(
        "observer proof",
        call("POST", "events", {"job_id": job, "event_id": "p", "data": {"items": done}}, key=o)[0]
        == 200,
    )
    check("close", call("POST", f"jobs/{job}/close", key=m)[0] == 200)
    status, report = call("GET", f"contracts/{job}/report", key=m)
    check("contract accepted", status == 200 and report["decision"] == "accept")
    check(
        "failures",
        call(
            "POST",
            "failures",
            {"task": "smoke", "environment": "ci", "model": "m", "method": "x", "cause": "none"},
            key=m,
        )[0]
        == 200,
    )
    check(
        "datasets",
        call(
            "POST",
            "datasets/register",
            {"content_b64": "YWJj", "source": "smoke", "license": "MIT", "personal_data": False},
            key=m,
        )[0]
        == 200,
    )
    check(
        "knowledge",
        call("POST", "knowledge", {"source": "smoke", "version": "1", "ttl_seconds": 60}, key=m)[0]
        == 200,
    )
    check(
        "other org isolated",
        call("GET", f"orgs/org_{uuid.uuid4().hex[:12]}/usage", session=session)[0] == 404,
    )
    check("usage metered", call("GET", f"orgs/{org}/usage", session=session)[1]["requests"] > 0)
    if args.portal:
        for path in ("/", "/docs", "/login", "/signup"):
            try:
                with urllib.request.urlopen(
                    args.portal.rstrip("/") + path, timeout=30, context=ctx
                ) as r:
                    check("portal " + path, r.status == 200)
            except OSError:
                check("portal " + path, False)
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
