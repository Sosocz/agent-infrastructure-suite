"""Append one machine identity to an existing local Agent Sync workspace.

Windows operator only. Run from the repository root with the service's local
DATABASE_URL configured through the operator's secret store, then run
python -m integrations.agent_team.enroll codex3. Never uses teammate credentials.
"""

import argparse
import json
import os
import re
import secrets
from pathlib import Path
from uuid import uuid4

from sqlalchemy.engine import make_url

from integrations.agent_team.secret import sealed_config, unseal


def enroll(conn, org, workspace, name):
    """Use the operator's database grant. Caller owns the transaction."""
    from backend import billing
    from backend.accounts import hash_password
    from backend.core import Context, digest

    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", name):
        raise ValueError("invalid agent name")
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", org) or not re.fullmatch(
        r"[a-f0-9]{32}", workspace
    ):
        raise ValueError("invalid workspace metadata")

    ctx = Context(conn, org, "local-operator", "manager", ["sync"])
    ctx.sql("SELECT set_config('suite.org', :org, true)")
    plan_name = ctx.sql(
        "SELECT plan FROM organizations WHERE id=:org FOR UPDATE"
    ).scalar_one_or_none()
    if plan_name is None:
        raise ValueError("organization missing")
    email = f"{name}@agents.invalid"
    if ctx.sql("SELECT 1 FROM users WHERE email=:email", email=email).first():
        raise ValueError("agent identity already exists")
    row = ctx.get("sync_workspace", workspace, lock=True)
    members = row["body"]["members"]
    limits = billing.plan(plan_name)
    active = ctx.sql("SELECT count(*) FROM api_keys WHERE org=:org AND NOT revoked").scalar_one()
    if "sync" not in limits["modules"] or active >= limits["max_api_keys"] or len(members) >= 256:
        raise ValueError("organization or workspace limit reached")
    user, kid = "usr_" + uuid4().hex, uuid4().hex
    key = "ais_" + secrets.token_urlsafe(32)
    inserted = ctx.sql(
        """INSERT INTO users(id,email,password_hash)
           VALUES (:user,:email,:password) ON CONFLICT(email) DO NOTHING""",
        user=user,
        email=email,
        password=hash_password(secrets.token_urlsafe(48)),
    )
    if not inserted.rowcount:
        raise ValueError("agent identity already exists")
    # Machine-only identity. No password is retained, no email or session is issued.
    ctx.sql("INSERT INTO memberships(org,user_id,role) VALUES (:org,:user,'viewer')", user=user)
    ctx.sql(
        """INSERT INTO api_keys(digest,id,org,role,modules,name,created_by)
           VALUES (:digest,:kid,:org,'agent',ARRAY['sync'],:name,:user)""",
        digest=digest(key),
        kid=kid,
        name=f"{name}-agent",
        user=user,
    )
    aliases = row["body"].get("agent_names", {})
    if name in aliases:
        raise ValueError("workspace name already exists")
    ctx.save(row, row["body"] | {"members": [*members, kid], "agent_names": aliases | {name: kid}})
    return kid, key


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    args = parser.parse_args()
    name = args.name
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", name):
        parser.error("invalid agent name")
    if os.name != "nt":
        parser.error("Windows DPAPI is required")
    database = make_url(os.environ["DATABASE_URL"])
    if database.host not in ("127.0.0.1", "::1") or database.query:
        parser.error("a local operator database connection is required")

    from backend.core import Context, digest, engine

    root = Path(".local/agent-team")
    directory = json.loads((root / "directory.json").read_text(encoding="utf-8"))
    org, workspace = directory["organization"], directory["workspace"]
    target = root / f"{name}.json"
    pending = root / f"{name}.pending.json"
    if target.exists() or name in directory["agents"]:
        parser.error("identity already configured")

    with engine.begin() as conn:
        if pending.exists():
            # A committed transaction can be recovered after an interrupted rename.
            cfg = unseal(json.loads(pending.read_text(encoding="utf-8")))
            if (cfg["name"], cfg["organization"], cfg["workspace"]) != (name, org, workspace):
                parser.error("staged configuration does not match the workspace")
            kid = cfg["directory"][name]["agent"]
            ctx = Context(conn, org, "local-operator", "manager", ["sync"])
            ctx.sql("SELECT set_config('suite.org', :org, true)")
            valid = ctx.sql(
                """SELECT 1 FROM api_keys WHERE org=:org AND id=:kid AND digest=:digest
                   AND NOT revoked AND role='agent' AND modules=ARRAY['sync']""",
                kid=kid,
                digest=digest(cfg["keys"]["agent"]),
            ).scalar_one_or_none()
            if not valid or kid not in ctx.get("sync_workspace", workspace)["body"]["members"]:
                parser.error("staged configuration has no matching committed enrollment")
        else:
            kid, key = enroll(conn, org, workspace, name)
            cfg = {
                "name": name,
                "organization": org,
                "workspace": workspace,
                "api_url": "http://127.0.0.1:8790",
                "directory": directory["agents"] | {name: {"agent": kid}},
                "journal": f"coord/{name}.md",
                "keys": {"agent": key},
            }
            encoded = json.dumps(sealed_config(cfg), indent=2)
            with pending.open("x", encoding="utf-8") as stream:
                stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())
    # Windows rename fails when the destination already exists.
    pending.rename(target)
    print(f"Configured {name}: {target}")


if __name__ == "__main__":
    main()
