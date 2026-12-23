"""Provision a team of coding agents on Agent Sync through the public account API.

    python -m integrations.agent_team.provision --api http://127.0.0.1:8790 \
        --out .local/agent-team claude codex1 codex2

Each agent is a separate member (its own user), so reviews between agents are reviews by another
member and an agent cannot review itself. The first name owns the organization and invites the
others. Every agent gets `agent`, `reviewer` and `manager` keys limited to the `sync` module (or
only the `roles` asked for; the owner always gets a manager key, which creates the workspace).
Keys count against the plan's `max_api_keys`: a team of N agents with all roles needs 3N keys. Output: one configuration file per agent (secrets,
sealed with Windows DPAPI on Windows; keep out of version control) and `directory.json` (public key IDs only).

Email verification and invitation codes are returned only by a development server
(AIS_DEV_MODE=1). Elsewhere, verify with the operator CLI and pass invitation tokens by hand.
"""

import argparse
import json
import os
import secrets
from pathlib import Path

from ais_client import AccountClient, Client

from integrations.agent_team.secret import seal

ROLES = ("agent", "reviewer", "manager")


def provision(
    api,
    names,
    out,
    *,
    domain="agents.invalid",
    journals=None,
    transport=None,
    roles=ROLES,
    seal_keys=os.name == "nt",
    public_api=None,
):
    kw = {"transport": transport} if transport else {}
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    accounts, keys, passwords = {}, {}, {}
    owner = names[0]
    org = None
    for name in names:
        passwords[name] = secrets.token_urlsafe(24)
        acct = AccountClient(api, **kw)
        signup = acct.signup(f"{name}@{domain}", passwords[name], f"team-{name}")
        token = signup["email_verification"].get("token")
        if not token:
            raise SystemExit("Email codes are not returned: verify accounts with the operator CLI.")
        acct.verify_email(token)
        accounts[name] = acct
        if name == owner:
            org = signup["organization"]["id"]
        else:
            invite = accounts[owner].invite(org, f"{name}@{domain}", role="developer")
            acct.accept_invitation(invite["invitation"]["token"])
    for name in names:
        keys[name] = {
            role: accounts[name].create_api_key(
                org, name=f"{name}-{role}", role=role, modules=["sync"]
            )
            for role in ROLES
            if role in roles or (name == owner and role == "manager")
        }
    directory = {name: {role: k["id"] for role, k in keys[name].items()} for name in names}
    members = [kid for ids in directory.values() for kid in ids.values()]
    workspace = Client(api, keys[owner]["manager"]["key"], **kw).sync(
        "create_workspace", request_id="team-bootstrap", members=members
    )["workspace"]
    for name in names:
        config = {
            "name": name,
            "api_url": public_api or api,
            "organization": org,
            "workspace": workspace,
            "keys": {role: k["key"] for role, k in keys[name].items()},
            "directory": directory,
            "journal": (journals or {}).get(name),
            "account": {"email": f"{name}@{domain}", "password": passwords[name]},
        }
        (out / f"{name}.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
        if seal_keys:
            seal(out / f"{name}.json")  # DPAPI, current Windows user: see secret.py
    (out / "directory.json").write_text(
        json.dumps({"organization": org, "workspace": workspace, "agents": directory}, indent=2),
        encoding="utf-8",
    )
    return {"organization": org, "workspace": workspace, "directory": directory}


def main():
    cli = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    cli.add_argument("--api", required=True)
    cli.add_argument("--out", required=True)
    cli.add_argument("--journal-dir", help="write each agent's mirror lines to <dir>/<name>.md")
    cli.add_argument("names", nargs="+")
    args = cli.parse_args()
    journals = (
        {n: str(Path(args.journal_dir) / f"{n}.md") for n in args.names}
        if args.journal_dir
        else None
    )
    result = provision(args.api, args.names, args.out, journals=journals)
    print(json.dumps({"workspace": result["workspace"], "agents": list(result["directory"])}))


if __name__ == "__main__":
    main()
