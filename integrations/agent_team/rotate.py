"""Operator-only rotation of an existing Sync agent secret without changing its public ID."""

import json
import os
import secrets
from tempfile import NamedTemporaryFile

from integrations.agent_team.secret import SCHEME, sealed_config, unseal


def read_config(path):
    raw = json.loads(path.read_text(encoding="utf-8"))
    if raw.get("sealed", {}).get("scheme") != SCHEME or "keys" in raw:
        raise ValueError("sealed configuration required")
    return unseal(raw)


def rotate(engine, path):
    """Lock, stage a sealed replacement, commit then install. Re-run after interruption."""
    if os.name != "nt" or engine.url.host not in ("127.0.0.1", "::1") or engine.url.query:
        raise ValueError("local Windows operator required")
    import msvcrt

    # Keep one stable lock inode across replacement and crash recovery.
    cfg = read_config(path)
    with path.with_suffix(".rotation.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise RuntimeError("rotation in progress") from exc
        try:
            if read_config(path) != cfg:
                raise ValueError("obsolete configuration")
            return _rotate(engine, path, cfg)
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def _rotate(engine, path, cfg):
    from backend.core import Context, digest

    pending = path.with_suffix(".rotation.pending")
    name = cfg["name"]
    kid = cfg["directory"][name]["agent"]
    old = digest(cfg["keys"]["agent"])
    with engine.begin() as conn:
        ctx = Context(conn, cfg["organization"], kid, "agent", ["sync"])
        ctx.sql("SELECT set_config('suite.org',:org,true)")
        current = ctx.sql("""SELECT digest FROM api_keys WHERE org=:org AND id=:source
            AND role='agent' AND modules=ARRAY['sync'] AND NOT revoked FOR UPDATE""").scalar_one_or_none()
        if (
            current is None
            or kid not in ctx.get("sync_workspace", cfg["workspace"])["body"]["members"]
        ):
            raise ValueError("inactive member")
        if pending.exists():
            staged = read_config(pending)
            if (staged | {"keys": {}}) != (cfg | {"keys": {}}) or (
                staged["keys"] | {"agent": None}
            ) != (cfg["keys"] | {"agent": None}):
                raise ValueError("pending configuration mismatch")
            new = digest(staged["keys"]["agent"])
        else:
            if current != old:
                raise ValueError("obsolete configuration")
            secret = "ais_" + secrets.token_urlsafe(32)
            new = digest(secret)
            staged = cfg | {"keys": cfg["keys"] | {"agent": secret}}
            with NamedTemporaryFile(
                mode="w",
                dir=path.parent,
                prefix=".rotation-",
                suffix=".writing",
                encoding="utf-8",
                delete=False,
            ) as file:
                scratch = file.name
                json.dump(sealed_config(staged), file)
                file.flush()
                os.fsync(file.fileno())
            os.replace(scratch, pending)
        if current == old:
            ctx.sql("UPDATE api_keys SET digest=:new WHERE org=:org AND id=:source", new=new)
        elif current != new:
            raise ValueError("rotation conflict")
    os.replace(pending, path)
    return kid
