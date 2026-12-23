"""Pytest plugin: replay every successful request of the suite as someone who must not succeed.

    AIS_REPLAY=out.jsonl python -m pytest -p tests.qualification.replay_isolation tests

After each 2xx answer the same bytes are sent again, inside the same application, by
  anonymous  no credential
  foreign    a key with the same role and every product, or a verified user, of another organization
and, once per route, by a foreign key of each role. The original caller never sees these requests.
`report.py` reads the output. Nothing here asserts: a finding must stay visible next to its request.
"""

import json
import os
import re
import secrets
import traceback

from fastapi import FastAPI
from sqlalchemy import text

OUT = os.environ["AIS_REPLAY"] + f".{os.getpid()}"
PUBLIC = {"/v1/health", "/v1/ready", "/v1/plans", "/openapi.json", "/docs"}
inner = FastAPI.__call__
strangers, seen, samples = {}, set(), {}


async def send_again(app, scope, body, headers):
    """Return status and body of the request with other credentials."""
    drop = {b"x-api-key", b"authorization", b"content-length"}
    kept = [(k, v) for k, v in scope["headers"] if k.lower() not in drop]
    copy = {**scope, "headers": kept + headers, "ais_replay": True, "state": {}}
    for key in ("route", "endpoint", "path_params", "app", "router"):
        copy.pop(key, None)
    sent, chunks, status = False, [], [0]

    async def receive():
        nonlocal sent
        if sent:
            return {"type": "http.disconnect"}
        sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message):
        if message["type"] == "http.response.start":
            status[0] = message["status"]
        elif message["type"] == "http.response.body":
            chunks.append(message.get("body", b""))

    try:
        await inner(app, copy, receive, send)
    except Exception:  # noqa: BLE001 - the server would answer 500, keep the reason
        return 500, traceback.format_exc()[-600:]
    return status[0], b"".join(chunks).decode("utf-8", "replace")


def stranger(role, method):
    """A key of an organization that no test knows, with every product.

    Reads use an organization that never writes, so any value it receives comes from someone else.
    """
    from backend import billing, core

    name, role = role, (role, method == "GET")
    if role not in strangers:
        org = "stranger-" + secrets.token_hex(6)
        strangers[role] = core.issue(org, name, set(billing.CAPABILITIES))[1]
        best = max(billing.plans(), key=lambda n: len(billing.plan(n)["modules"]))
        with core.engine.begin() as conn:
            conn.execute(
                text("UPDATE organizations SET plan=:p WHERE id=:o"), {"p": best, "o": org}
            )
    return [(b"x-api-key", strangers[role].encode())]


def stranger_session():
    from backend import accounts, core

    if "session" not in strangers:
        token, user = "ais_sess_" + secrets.token_urlsafe(32), secrets.token_hex(16)
        with core.engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO users(id,email,password_hash,email_verified_at)"
                    " VALUES(:u,:e,:h,clock_timestamp())"
                ),
                {
                    "h": accounts.hash_password(secrets.token_hex(16)),
                    "u": user,
                    "e": user + "@example.test",
                },
            )
            conn.execute(
                text(
                    "INSERT INTO sessions(digest,user_id,expires_at)"
                    " VALUES(:d,:u,clock_timestamp()+interval '1 day')"
                ),
                {"d": core.digest(token), "u": user},
            )
        strangers["session"] = token
    return [(b"authorization", b"Bearer " + strangers["session"].encode())]


def role_of(key):
    from backend import core

    with core.engine.connect() as conn:
        return conn.execute(
            text("SELECT role FROM api_keys WHERE digest=:d"), {"d": core.digest(key)}
        ).scalar_one_or_none()


def record(**row):
    with open(OUT, "a", encoding="utf-8") as out:
        out.write(json.dumps(row) + "\n")


async def call(app, scope, receive, send):
    path = scope.get("path", "")
    if scope["type"] != "http" or scope.get("ais_replay") or path in PUBLIC:
        return await inner(app, scope, receive, send)
    body, answer, status = [], [], [0]

    async def tap_in():
        message = await receive()
        if message["type"] == "http.request":
            body.append(message.get("body", b""))
        return message

    async def tap_out(message):
        if message["type"] == "http.response.start":
            status[0] = message["status"]
        elif message["type"] == "http.response.body":
            answer.append(message.get("body", b""))
        await send(message)

    await inner(app, scope, tap_in, tap_out)
    headers = {k.lower(): v.decode("latin-1") for k, v in scope["headers"]}
    key, bearer = headers.get(b"x-api-key"), headers.get(b"authorization")
    if not 200 <= status[0] < 300 or not (key or bearer) or not hasattr(app, "openapi"):
        return
    raw, said = b"".join(body), b"".join(answer).decode("utf-8", "replace")
    route = (
        scope["method"]
        + " "
        + re.sub(r"\{(\w+):\w+\}", r"{\1}", getattr(scope.get("route"), "path", path))
    )
    common = {"route": route, "path": path, "test": os.environ.get("PYTEST_CURRENT_TEST", "")}
    if len(raw) < 40_000 and (samples.setdefault(route, 0)) < 8:
        samples[route] += 1
        record(**common, who="sample", status=status[0], method=scope["method"],
               query=scope.get("query_string", b"").decode(), body=raw.decode("utf-8", "replace"))  # fmt: skip
    try:
        role = role_of(key) if key else None
        other = stranger(role, scope["method"]) if role else stranger_session()
    except Exception as exc:  # noqa: BLE001 - some tests run without the tenant tables
        return record(**common, who="setup", status=0, detail=repr(exc)[:200])
    code, text_ = await send_again(app, scope, raw, [])
    record(**common, who="anonymous", status=code, detail=text_[:300])
    code, text_ = await send_again(app, scope, raw, other)
    # Values that the first organization learned and did not send: they must not reach the second.
    asked = path + scope.get("query_string", b"").decode() + raw.decode("utf-8", "replace")
    learned = {v for v in re.findall(r'"([^"\\]{12,})"', said) if v not in asked}
    leaked = sorted(v for v in learned if f'"{v}"' in text_)[:5] if code < 300 else []
    record(**common, who="foreign", as_=role or "session", status=code, leaked=leaked,
           detail=text_[:600] if code >= 500 or code < 300 else text_[:120])  # fmt: skip
    if key and route not in seen:
        seen.add(route)
        for name in ("manager", "agent", "observer", "reviewer", "reader"):
            code, text_ = await send_again(app, scope, raw, stranger(name, scope["method"]))
            record(**common, who="role", as_=name, status=code, detail=text_[:200])


FastAPI.__call__ = call
