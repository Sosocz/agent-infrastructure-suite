"""Create a local signed receipt, restore PostgreSQL, verify the restored trust and signer."""

import json
import os
import subprocess
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import psycopg
from sqlalchemy.engine import make_url


def main():
    root = Path.cwd()
    u = make_url(Path(".local/t72-c1-url").read_text())
    os.environ["DATABASE_URL"] = u.render_as_string(hide_password=False)
    signer = root / ".local/t72-c1-restore-keys"
    signer.mkdir(exist_ok=True, mode=0o700)
    os.environ["AIS_SIGNING_KEY_DIR"] = str(signer)
    os.environ["AIS_SIGNING_RING"] = "restore-" + uuid4().hex
    from ais_client.verify import verify_certificate_offline
    from fastapi.testclient import TestClient

    from backend.admin import run
    from backend.core import issue
    from backend.main import app

    org = "restore_" + uuid4().hex
    run(["signing-key", "init"])
    _, manager = issue(org, "manager", ["verify"])
    observer_id, observer = issue(org, "observer", ["verify"])
    with TestClient(app) as web:

        def post(path, data, key=manager):
            r = web.post("/v1/verify/" + path, json=data, headers={"X-API-Key": key})
            r.raise_for_status()
            return r.json()

        digest = sha256(b"completed").hexdigest()
        job = post(
            "prepare",
            {
                "observer": observer_id,
                "request_id": "restore",
                "critical": ["result"],
                "revision": "r1",
                "criterion_sha256": "a" * 64,
                "artifacts": {"result": digest},
            },
        )
        post(
            "observe",
            {
                "job_id": job["id"],
                "scope": job["scope"],
                "event_id": "done",
                "data": {"items": [{"item": "result", "status": "success", "sha256": digest}]},
            },
            observer,
        )
        assert post(job["id"] + "/finalize", {})["decision"] == "accept"
        signed = post(job["id"] + "/certificate", {})
    trust = run(["trust-export", org])
    verify_certificate_offline(
        signed, trust, organization=org, job_id=job["id"], scope=job["scope"]
    )
    env = dict(os.environ, PGPASSWORD=Path(".local/db-password").read_text())
    dump = root / ".local/t72-c1-backup.dump"
    args = ["-h", "host.docker.internal", "-p", str(u.port), "-U", "suite_admin"]
    docker = [
        "docker",
        "run",
        "--rm",
        "-e",
        "PGPASSWORD",
        "--mount",
        f"type=bind,source={root / '.local'},target=/evidence",
        "postgres:17",
    ]
    subprocess.run(
        [
            *docker,
            "pg_dump",
            *args,
            "-Fc",
            "--no-owner",
            "--no-acl",
            "-f",
            "/evidence/t72-c1-backup.dump",
            u.database,
        ],
        env=env,
        check=True,
        capture_output=True,
    )
    target = "ais_c1_restore_" + uuid4().hex[:8] + "_test"
    with psycopg.connect(
        host=u.host,
        port=u.port,
        user="suite_admin",
        password=env["PGPASSWORD"],
        dbname="postgres",
        autocommit=True,
    ) as conn:
        conn.execute(
            psycopg.sql.SQL("CREATE DATABASE {} OWNER suite").format(psycopg.sql.Identifier(target))
        )
    subprocess.run(
        [
            *docker,
            "pg_restore",
            *args,
            "--no-owner",
            "--no-acl",
            "--role=suite",
            "-d",
            target,
            "/evidence/t72-c1-backup.dump",
        ],
        env=env,
        check=True,
        capture_output=True,
    )
    child = dict(
        os.environ, DATABASE_URL=u.set(database=target).render_as_string(hide_password=False)
    )
    code = 'from backend.admin import run; from backend import issuers; from backend.attestations import Registry; from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey; import json,sys; trust=run(["trust-export",sys.argv[1]]); key=issuers.private(Registry.model_validate(trust)); Ed25519PublicKey.from_public_bytes(key.public_key().public_bytes_raw()).verify(key.sign(b"restore"),b"restore"); print(json.dumps(trust))'
    restored = json.loads(
        subprocess.check_output(
            [__import__("sys").executable, "-c", code, org], env=child, text=True
        )
    )
    assert restored == trust
    verify_certificate_offline(
        signed, restored, organization=org, job_id=job["id"], scope=job["scope"]
    )
    print(
        json.dumps(
            {
                "database": target,
                "certificate_offline_verified_after_restore": True,
                "trust_registry_identical": True,
                "private_keys": "restored registry loads retained local signer; signature verified",
                "dump_sha256": sha256(dump.read_bytes()).hexdigest(),
            }
        )
    )


if __name__ == "__main__":
    main()
