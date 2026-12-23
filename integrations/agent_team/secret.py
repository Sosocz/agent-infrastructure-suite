"""Protect an agent's API keys at rest with Windows DPAPI (current user scope).

    python -m integrations.agent_team.secret seal .local/agent-team/claude.json [...]

`seal` moves `keys` and `account` of a team configuration into a DPAPI blob bound to the current
Windows user and to the agent's name (as entropy), then rewrites the file. A sealed file copied to
another account or machine, a backup or an accidental upload reveals no key.

What DPAPI does not do: any process running as the same Windows user can unseal. Agents that run
under one Windows account are therefore not technically separated from each other's keys; keys stay
limited to the `sync` module of the team organization and can be revoked individually. For
separation between agents, run each agent under its own Windows account (D-14 vocabulary: the
separation level is then `distinct_member` with distinct OS principals).
"""

import base64
import ctypes
import json
import os
import sys
from ctypes import wintypes
from pathlib import Path

SCHEME = "dpapi-current-user"
_UI_FORBIDDEN = 0x1


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data):
    buffer = ctypes.create_string_buffer(data, len(data))
    return _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), buffer


def _call(function, data, entropy):
    if os.name != "nt":
        raise OSError("DPAPI is available on Windows only")
    source, _keep1 = _blob(data)
    extra, _keep2 = _blob(entropy)
    out = _Blob()
    ok = function(
        ctypes.byref(source),
        None,
        ctypes.byref(extra),
        None,
        None,
        _UI_FORBIDDEN,
        ctypes.byref(out),
    )
    if not ok:
        raise ctypes.WinError()
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def protect(data: bytes, entropy: bytes) -> bytes:
    return _call(ctypes.windll.crypt32.CryptProtectData, data, entropy)


def unprotect(blob: bytes, entropy: bytes) -> bytes:
    return _call(ctypes.windll.crypt32.CryptUnprotectData, blob, entropy)


def _entropy(name):
    return b"ais-agent-team:" + name.encode()


def sealed_config(cfg):
    if "sealed" in cfg:
        return cfg
    cfg = cfg.copy()
    secret = {"keys": cfg.pop("keys"), "account": cfg.pop("account", None)}
    blob = protect(json.dumps(secret).encode(), _entropy(cfg["name"]))
    cfg["sealed"] = {"scheme": SCHEME, "blob": base64.b64encode(blob).decode()}
    return cfg


def seal(path):
    path = Path(path)
    cfg = json.loads(path.read_text(encoding="utf-8"))
    if "sealed" in cfg:
        return False
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(sealed_config(cfg), indent=2), encoding="utf-8")
    os.replace(tmp, path)
    return True


def unseal(cfg):
    """Return the configuration with `keys` and `account` restored (in memory only)."""
    if "sealed" not in cfg:
        return cfg
    sealed = cfg["sealed"]
    if sealed.get("scheme") != SCHEME:
        raise ValueError("unknown sealing scheme")
    secret = json.loads(unprotect(base64.b64decode(sealed["blob"]), _entropy(cfg["name"])))
    return {k: v for k, v in cfg.items() if k != "sealed"} | secret


def main(argv):
    if len(argv) < 2 or argv[0] != "seal":
        sys.stderr.write("usage: python -m integrations.agent_team.secret seal FILE...\n")
        return 2
    for name in argv[1:]:
        print(f"{name}: {'sealed' if seal(name) else 'already sealed'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
