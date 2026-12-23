import json
import os
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest
from ais_client.verify import verify_certificate_offline

from integrations.verify.files import check
from tests.independent.test_v2_stdio import stdio  # noqa: F401


def test_observer_rejects_replaced_policy_and_links(tmp_path):
    files = tmp_path / "outputs"
    files.mkdir()
    manifest = b"item,sha256\na," + b"0" * 64 + b"\n"
    pinned = sha256(manifest).hexdigest()
    with pytest.raises(ValueError):
        check("job", files, manifest + b"\n", pinned)
    for invalid in [
        manifest.replace(b"a,", b"../outside,"),
        manifest + manifest.splitlines(keepends=True)[1],
    ]:
        with pytest.raises(ValueError):
            check("job", files, invalid, sha256(invalid).hexdigest())
    private = tmp_path / "outside"
    private.write_bytes(b"fixture")
    (files / "a.bin").hardlink_to(private)
    with pytest.raises(ValueError):
        check("job", files, manifest, pinned)


def test_separate_observer_and_signed_rejection(stdio, db, monkeypatch, tmp_path):  # noqa: F811
    from backend.issuers import manage, registry

    keys = tmp_path / "keys"
    keys.mkdir(mode=0o700)
    monkeypatch.setenv("AIS_SIGNING_KEY_DIR", str(keys))
    monkeypatch.setenv("AIS_SIGNING_RING", uuid4().hex)
    with db.begin() as conn:
        manage(conn, "init")
    files = tmp_path / "outputs"
    files.mkdir()
    ids = [f"invoice-{i:03d}" for i in range(100)]
    manifest = tmp_path / "manifest.csv"
    manifest.write_text(
        "item,sha256\n" + "".join(f"{i},{sha256(i.encode()).hexdigest()}\n" for i in ids),
        encoding="utf-8",
    )
    pinned = sha256(manifest.read_bytes()).hexdigest()
    job = stdio(
        "ais_create_job", {"items": dict.fromkeys(ids, 1), "contract": {"minimum_coverage": "1"}}
    )["id"]
    for i in ids[:90]:
        (files / f"{i}.bin").write_bytes(i.encode())
    (files / f"{ids[90]}.bin").write_bytes(b"altered")
    claimed = [{"item": i, "status": "success"} for i in ids]
    stdio(
        "ais_record_event",
        {"event": {"job_id": job, "event_id": "claims", "data": {"items": claimed}}},
        role="agent",
    )
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            str(Path("integrations/verify/files.py").resolve()),
            job,
            str(files),
            str(manifest),
            pinned,
        ],
        env={k: v for k, v in os.environ.items() if k.upper() in {"PATH", "SYSTEMROOT", "WINDIR"}},
        capture_output=True,
        text=True,
        timeout=10,
        check=True,
    )
    args = json.loads(result.stdout)
    assert args["event"]["data"]["items"][90]["status"] == "failed"
    assert not stdio("ais_record_event", args, role="observer")["duplicate"]
    assert stdio("ais_record_event", args, role="observer")["duplicate"]
    receipt = stdio("ais_close_job", {"job_id": job})
    assert (receipt["claimed"], receipt["validated"], receipt["errors"], receipt["skipped"]) == (
        100,
        90,
        1,
        9,
    )
    signed = stdio("ais_export_certificate", {"job_id": job})
    with db.begin() as conn:
        trust = registry(conn, stdio.org).model_dump()
    result = verify_certificate_offline(
        signed, trust, organization=stdio.org, job_id=job, scope=None
    )
    assert result["signature_valid"] and result["claims"]["decision"] == "reject"
