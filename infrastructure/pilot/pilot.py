"""Operate the private pilot on this machine. Python 3.11 or later and Docker, nothing to install.

    python infrastructure/pilot/pilot.py init            create the secrets, the backup key and the settings
    python infrastructure/pilot/pilot.py up              build, migrate, start everything, create the signing key
    python infrastructure/pilot/pilot.py status          one line per check, exit code 1 if one fails
    python infrastructure/pilot/pilot.py backup          one verified backup now
    python infrastructure/pilot/pilot.py restore NAME --identity FILE
    python infrastructure/pilot/pilot.py rotate-db       new passwords for every database login
    python infrastructure/pilot/pilot.py rotate-signing  new certificate key, old certificates stay valid
    python infrastructure/pilot/pilot.py export-keys     encrypted copy of the certificate keys
    python infrastructure/pilot/pilot.py import-keys NAME --identity FILE   on a new machine, after restore
    python infrastructure/pilot/pilot.py admin ...       backend.admin commands (verify-email, set-plan, revoke...)
    python infrastructure/pilot/pilot.py compose ...     any docker compose command

Secrets are never printed. AIS_STATE moves the state folder, default infrastructure/pilot/state.
"""

import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATE = Path(os.getenv("AIS_STATE") or HERE / "state").resolve()
SECRETS, GENERATED, BACKUPS = STATE / "secrets", STATE / "generated", STATE / "backups"
IDENTITY = STATE / "MOVE-OFFLINE-backup-identity.txt"
SETTINGS = STATE / "pilot.env"
LOGINS = {
    "db_admin": "postgres",
    "db_owner": "suite",
    "db_runtime": "ais_runtime",
    "db_backup": "ais_backup",
    "db_monitor": "ais_monitor",
}
NAME = re.compile(r"\d{8}T\d{6}Z")
DEFAULTS = """\
# Settings of the pilot, no secret here. Apply a change with: pilot.py up
AIS_PORTAL_HOST=pilot.localhost
AIS_API_HOST=api.pilot.localhost
# "internal" is a private authority. Put an e-mail address for a public certificate: both names must then lead to
# this machine, on ports 80 and 443.
AIS_TLS=internal
# 127.0.0.1 keeps the pilot on this machine. 0.0.0.0 opens it to the network.
AIS_BIND=127.0.0.1
AIS_HTTPS_PORT=443
AIS_HTTP_PORT=80
# Addresses allowed to connect, separated by spaces. private_ranges is any private network.
AIS_ALLOWED_NETWORKS=private_ranges
# About one process per core left free by PostgreSQL. 12 at most with the 200 connections of the database.
AIS_WORKERS=4
AIS_SESSION_TTL_HOURS=24
# Limits: per address at the door, per key and organization in the API, account attempts. 0 disables the two AIS_RATE.
AIS_EDGE_PER_10S=600
AIS_EDGE_ANONYMOUS_PER_10S=100
AIS_RATE_KEY_PER_SECOND=20
AIS_RATE_ORG_PER_SECOND=50
AIS_AUTH_PEER_PER_10S=12
AIS_AUTH_TOTAL_PER_10S=40
AIS_BACKUP_EVERY_SECONDS=3600
AIS_BACKUP_KEEP_HOURS=48
AIS_BACKUP_KEEP_DAYS=30
"""

# The proxy reserves memory for each address in proportion to its limit: a huge "unlimited" value kills it.
BOUNDS = {
    "AIS_EDGE_PER_10S": (1, 100_000),
    "AIS_EDGE_ANONYMOUS_PER_10S": (1, 100_000),
    "AIS_WORKERS": (1, 12),
    "AIS_BACKUP_EVERY_SECONDS": (60, 86_400),
}


def settings():
    lines = SETTINGS.read_text(encoding="utf-8").splitlines()
    values = dict(x.split("=", 1) for x in lines if "=" in x and not x.startswith("#"))
    for name, (low, high) in BOUNDS.items():
        if not low <= int(values.get(name, low)) <= high:
            raise SystemExit(f"{name} must be between {low} and {high}")
    return values


def command_line(*args):
    base = ["docker", "compose", "-f", str(HERE / "compose.yml"), "--env-file", str(SETTINGS)]
    digest = lambda *files: hashlib.sha256(
        b"".join(f.read_bytes() for f in files if f.exists())  # a delivery has no laboratory
    ).hexdigest()
    lab = HERE.parents[1] / "research" / "next"
    return [*base, *args], os.environ | {
        "AIS_STATE": STATE.as_posix(),
        "AIS_CADDYFILE_SHA256": digest(HERE / "Caddyfile"),
        "AIS_LAB_SHA256": digest(*(lab / f"{name}.py" for name in ("serve", "host", "catalogue"))),
    }


def compose(*args, check=True, **options):
    command, env = command_line(*args)
    return subprocess.run(command, env=env, check=check, **options)


def output(*args, **options):
    return compose(*args, stdout=subprocess.PIPE, **options).stdout.decode().strip()


def sql(statement, database="suite"):
    """As administrator, on the database's own socket. The statement travels on stdin, not in a command line."""
    args = ("exec", "-T", "db", "psql", "-U", "postgres", "-d", database, "-qAt", "-v")
    return output(*args, "ON_ERROR_STOP=1", input=statement.encode())


def write(path, text, mode=0o444):
    """Containers run under other accounts: files are readable, the 0700 state folder keeps everyone else out."""
    fresh = path.with_name(path.name + ".new")
    fresh.unlink(missing_ok=True)
    fresh.write_text(text, encoding="utf-8", newline="\n")
    fresh.chmod(mode)
    if path.exists():
        path.chmod(0o600)
    fresh.replace(path)


def private(path):
    path.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        user = os.environ["USERNAME"]
        subprocess.run(
            ["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:(OI)(CI)F"],
            check=True,
            stdout=subprocess.DEVNULL,
        )
    else:
        path.chmod(0o700)


def generate():
    """Files that follow from the settings."""
    values = settings()
    authority = "internal" if values["AIS_TLS"] == "internal" else "public"
    urls = [
        f"https://{values['AIS_API_HOST']}/v1/ready",
        f"https://{values['AIS_PORTAL_HOST']}/",
    ]
    targets = [{"targets": urls, "labels": {"authority": authority}}]
    write(GENERATED / "targets.json", json.dumps(targets, indent=1) + "\n")
    hook = (SECRETS / "alert_webhook").read_text().strip()
    receiver = {"name": "operator"}
    if hook:
        receiver["webhook_configs"] = [{"url_file": "/run/secrets/alert_webhook"}]
    config = {
        "route": {
            "receiver": "operator",
            "group_by": ["alertname"],
            "group_wait": "10s",
            "group_interval": "1m",
            "repeat_interval": "4h",
        },
        "receivers": [receiver],
        # When the machine does not answer, its consequences are noise.
        "inhibit_rules": [
            {
                "source_matchers": ["alertname=DatabaseDown"],
                "target_matchers": ["alertname=~ServerErrors|SlowAnswers"],
            }
        ],
    }
    write(GENERATED / "alertmanager.yml", json.dumps(config, indent=1) + "\n")


def init(_):
    if SECRETS.exists():
        raise SystemExit(f"{STATE} already holds secrets, nothing changed")
    private(STATE)
    for folder in (SECRETS, GENERATED, BACKUPS):
        folder.mkdir()
    write(STATE / ".gitignore", "*\n")
    BACKUPS.chmod(0o777)  # written by the container's account, inside the private folder
    write(SETTINGS, DEFAULTS, 0o600)
    for name in LOGINS:
        write(SECRETS / name, secrets.token_urlsafe(32))
    write(SECRETS / "alert_webhook", "")
    write(SECRETS / "backup_recipient", "")
    generate()
    compose("build", "--quiet", "backup")
    run = ("run", "--rm", "--no-deps", "-T", "--entrypoint", "age-keygen", "backup")
    identity = output(*run, stderr=subprocess.DEVNULL)
    write(IDENTITY, identity + "\n", 0o600)
    write(SECRETS / "backup_recipient", re.search(r"age1[a-z0-9]+", identity)[0] + "\n")
    print(f"Settings: {SETTINGS}\nBackup key: {IDENTITY}")
    print("Move the backup key to another place now: without it no backup can be read.")


def up(_):
    generate()
    compose("build", "--quiet")
    # The generated files are mounted one by one: their containers must see the new ones.
    compose("up", "-d", "--wait", "--remove-orphans")
    compose("up", "-d", "--no-deps", "--force-recreate", "prometheus", "alertmanager")
    if sql("SELECT count(*) FROM issuer_keys") == "0":
        admin_command("signing-key", "init")
        export_keys(None)
    values = settings()
    port = "" if values["AIS_HTTPS_PORT"] == "443" else ":" + values["AIS_HTTPS_PORT"]
    print(f"Portal https://{values['AIS_PORTAL_HOST']}{port}")
    print(f"API    https://{values['AIS_API_HOST']}{port}/v1")


def admin_command(*args):
    return output("run", "--rm", "--no-deps", "-T", "admin", "python", "-m", "backend.admin", *args)


def admin(args):
    print(admin_command(*args.rest))


def stamp():
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def export_keys(_):
    """The hourly backup never sees these keys. Copy them only when they change."""
    name = f"/backups/signing-keys-{stamp()}.tar.age"
    archive = output_bytes(
        "run", "--rm", "--no-deps", "-T", "admin", "tar", "-C", "/srv/keys", "-cf", "-", "."
    )
    seal = ("exec", "-T", "backup", "age", "-R", "/run/secrets/backup_recipient", "-o", name)
    compose(*seal, input=archive)
    print("Certificate keys copied, encrypted:", BACKUPS / name.rsplit("/", 1)[1])


def opened(name, identity, sha256=None):
    """Decrypt in the backup container. The key goes through stdin: that account could not read a private file."""
    script = "set -e; umask 077; cat > /tmp/identity; "
    if sha256:
        script += f"echo '{sha256}  {name}' | sha256sum -c - >&2; "
    command, env = command_line(
        *("run", "--rm", "--no-deps", "-T", "--entrypoint", "sh", "backup", "-c"),
        script + f"exec age -d -i /tmp/identity {name}",
    )
    with identity.open("rb") as key:
        return subprocess.Popen(command, env=env, stdin=key, stdout=subprocess.PIPE)


def import_keys(args):
    """Certificate keys of the former machine. Files already there are kept."""
    if not re.fullmatch(r"signing-keys-\d{8}T\d{6}Z\.tar\.age", args.name):
        raise SystemExit("name of a signing-keys file in " + str(BACKUPS))
    with opened("/backups/" + args.name, Path(args.identity).resolve(strict=True)) as source:
        archive = source.stdout.read()
    if source.returncode:
        raise SystemExit("the copy could not be read, nothing changed")
    unpack = ("tar", "-C", "/srv/keys", "-xf", "-")
    compose("run", "--rm", "--no-deps", "-T", "admin", *unpack, input=archive)
    active = sql("SELECT kid FROM issuer_keys WHERE state = 'active'")
    listing = ("run", "--rm", "--no-deps", "-T", "admin", "ls", "/srv/keys")
    if active + ".pem" not in output(*listing).split():
        raise SystemExit("the active certificate key is not in this copy: try a later one")
    print("Certificate keys back, the active one included")


def output_bytes(*args, **options):
    return compose(*args, stdout=subprocess.PIPE, **options).stdout


def rotate_signing(_):
    print(admin_command("signing-key", "rotate"))
    export_keys(None)


def rotate_db(args):
    for name in [args.login] if args.login else LOGINS:
        # Interrupted between the two, this login stays refused: run the command again.
        password = secrets.token_urlsafe(32)
        sql(f"ALTER ROLE {LOGINS[name]} PASSWORD '{password}'")
        write(SECRETS / name, password)
        print("changed", LOGINS[name])
    services = ("api", "backup", "database-metrics")
    compose("up", "-d", "--no-deps", "--force-recreate", "--wait", *services)


def backup(_):
    compose("exec", "-T", "backup", "sh", "/usr/local/bin/ais-backup", "once")


def manifest(name):
    # Read by the backup container's account, the only one with access to the folder.
    script = ("run", "--rm", "--no-deps", "-T", "--entrypoint", "cat", "backup")
    lines = output(*script, f"/backups/{name}/manifest.txt").split("\n")
    values = dict(line.rsplit(" ", 1) for line in lines if line)
    return values, {k[5:]: int(v) for k, v in values.items() if k.startswith("rows ")}


def restore(args):
    """Into a new database, checked, then swapped. The current one is kept under another name."""
    if not NAME.fullmatch(args.name):
        raise SystemExit("name of a folder in " + str(BACKUPS))
    identity = Path(args.identity).resolve(strict=True)
    values, expected = manifest(args.name)
    compose("up", "-d", "--wait", "db")
    fresh, old = "suite_new", "suite_before_" + stamp().lower()
    sql(f"DROP DATABASE IF EXISTS {fresh} WITH (FORCE)", "postgres")
    sql(f"CREATE DATABASE {fresh} TEMPLATE template0", "postgres")
    logins = ", ".join(role for role in LOGINS.values() if role != "postgres")
    sql(f"REVOKE ALL ON DATABASE {fresh} FROM PUBLIC", "postgres")
    sql(f"GRANT CONNECT ON DATABASE {fresh} TO {logins}", "postgres")
    folder = "/backups/" + args.name
    with opened(folder + "/db.dump.age", identity, values["sha256"]) as source:
        load = ("exec", "-T", "db", "pg_restore", "-U", "postgres", "--exit-on-error", "-d", fresh)
        done = compose(*load, stdin=source.stdout, check=False)
        source.stdout.close()
    if source.wait() or done.returncode:
        raise SystemExit("the backup could not be read, the current database is unchanged")
    found = {t: int(sql(f'SELECT count(*) FROM public."{t}"', fresh)) for t in expected}
    if found != expected:
        raise SystemExit("row counts differ from the manifest, the current database is unchanged")
    compose("stop", "api", "backup")
    carried = carry_revocations(fresh)
    sql(
        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname IN ('suite', 'suite_new')"
        " AND pid <> pg_backend_pid()",
        "postgres",
    )
    sql(f"ALTER DATABASE suite RENAME TO {old}", "postgres")
    sql(f"ALTER DATABASE {fresh} RENAME TO suite", "postgres")
    compose("up", "-d", "--wait", "admin", "api", "backup", "database-metrics", check=False)
    print(
        f"Restored {args.name}: {sum(found.values())} rows in {len(found)} tables, as in the manifest"
    )
    print(
        "Every session was closed."
        if carried is None
        else f"Every session was closed, {carried} later revocations kept."
    )
    print(f"The former database is kept as {old}. Drop it once you no longer need it.")


def carry_revocations(fresh):
    """An old copy would bring revoked keys back to life. Returns how many were revoked again, None if unknown."""
    sql("UPDATE sessions SET revoked = true", fresh)
    try:
        if sql("SELECT count(*) FROM organizations") == "0":
            raise subprocess.CalledProcessError(1, "empty database")
        keys = sql("SELECT id FROM api_keys WHERE revoked").split()
        issuers = sql("SELECT kid FROM issuer_keys WHERE state = 'revoked'").split()
    except subprocess.CalledProcessError:
        print(
            "WARNING: keys revoked after this backup work again. Revoke them now: see docs/runbook.md"
        )
        return None
    if not all(re.fullmatch("[0-9a-f]{1,64}", k) for k in keys + issuers):
        raise SystemExit("unexpected key identifier")
    listed = lambda ids: ", ".join(f"'{k}'" for k in ids) or "NULL"
    count = "WITH changed AS ({} RETURNING 1) SELECT count(*) FROM changed"
    a = sql(
        count.format(
            f"UPDATE api_keys SET revoked = true, revoked_at = now() WHERE NOT revoked AND id IN ({listed(keys)})"
        ),
        fresh,
    )
    b = sql(
        count.format(
            "UPDATE issuer_keys SET state = 'revoked', ended_at = coalesce(ended_at, now())"
            f" WHERE state <> 'revoked' AND kid IN ({listed(issuers)})"
        ),
        fresh,
    )
    return int(a) + int(b)


def status(_):
    failed = []

    def check(name, good, detail=""):
        failed.append(name) if not good else None
        print("OK  " if good else "FAIL", name, detail)

    rows = [json.loads(x) for x in output("ps", "-a", "--format", "json").splitlines()]
    state = {r["Service"]: r["State"] + (" " + r["Health"] if r["Health"] else "") for r in rows}
    for name in output("config", "--services").split():
        if name != "admin":
            good = state.get(name, "").startswith("running") and "unhealthy" not in state[name]
            check(name, good, state.get(name, "absent"))
    names = sorted(p.name for p in BACKUPS.iterdir() if NAME.fullmatch(p.name))
    age = None
    if names:
        made = datetime.strptime(names[-1], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        age = (datetime.now(UTC) - made).total_seconds()
    limit = 3 * int(settings()["AIS_BACKUP_EVERY_SECONDS"])
    check("backup", age is not None and age < limit, f"last {names[-1]}" if names else "none")
    check("certificate keys copied", any(BACKUPS.glob("signing-keys-*.tar.age")))
    check("backup key moved offline", not IDENTITY.exists())
    active = sql("SELECT kid FROM issuer_keys WHERE state = 'active'")
    check("one active certificate key", len(active.split()) == 1)
    free = shutil.disk_usage(STATE)
    check("disk", free.free / free.total > 0.15, f"{free.free / free.total:.0%} free")
    return bool(failed)


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name, function in {
        "init": init,
        "up": up,
        "status": status,
        "backup": backup,
        "rotate-signing": rotate_signing,
        "export-keys": export_keys,
    }.items():
        commands.add_parser(name).set_defaults(run=function)
    one = commands.add_parser("restore")
    one.add_argument("name")
    one.add_argument("--identity", required=True)
    one.set_defaults(run=restore)
    one = commands.add_parser("import-keys")
    one.add_argument("name")
    one.add_argument("--identity", required=True)
    one.set_defaults(run=import_keys)
    one = commands.add_parser("rotate-db")
    one.add_argument("login", nargs="?", choices=LOGINS)
    one.set_defaults(run=rotate_db)
    for name, function in {
        "admin": admin,
        "compose": lambda a: compose(*a.rest, check=False).returncode,
    }.items():
        one = commands.add_parser(name)
        one.add_argument("rest", nargs=argparse.REMAINDER)
        one.set_defaults(run=function)
    args = parser.parse_args()
    if args.command != "init" and not SETTINGS.exists():
        raise SystemExit("run init first")
    try:
        return args.run(args)
    except subprocess.CalledProcessError as exc:
        # Never the command's input: it can hold a password.
        raise SystemExit(
            f"failed: {' '.join(map(str, exc.cmd[6:12]))} ... (exit {exc.returncode})"
        ) from None


if __name__ == "__main__":
    sys.exit(main())
