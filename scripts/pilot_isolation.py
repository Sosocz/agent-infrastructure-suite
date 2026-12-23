"""Exercise real, separately confined MCP principals on a disposable local Docker network."""

import argparse
import json
import os
import secrets
import subprocess
import time
from contextlib import ExitStack
from pathlib import Path
from uuid import uuid4

API_START = r"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from backend.serve import configure
import uvicorn
import os
os.umask(0o077)
key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'api')])
now = datetime.now(timezone.utc)
cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
    .public_key(key.public_key()).serial_number(x509.random_serial_number())
    .not_valid_before(now-timedelta(minutes=1)).not_valid_after(now+timedelta(days=1))
    .add_extension(x509.SubjectAlternativeName([x509.DNSName('api')]), critical=False)
    .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
    .sign(key, hashes.SHA256()))
Path('/tmp/pilot.crt').write_bytes(cert.public_bytes(serialization.Encoding.PEM))
Path('/tmp/pilot.key').write_bytes(key.private_bytes(serialization.Encoding.PEM,
    serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
configure()
uvicorn.run('backend.main:app', host='0.0.0.0', port=8000, access_log=False,
    ssl_certfile='/tmp/pilot.crt', ssl_keyfile='/tmp/pilot.key')
"""

SEED = """
import json
from backend.serve import configure
configure()
from alembic import command
from alembic.config import Config
command.upgrade(Config('alembic.ini'), 'head')
from backend.core import issue
from backend.admin import run
run(['grant-runtime','ais_runtime'])
run(['signing-key','init'])
print(json.dumps({role:issue('pilot',role,['verify']) for role in ('manager','agent','observer')}
    | {'foreign':issue('other','observer',['verify'])}))
"""

WORKER = r"""
import io, json, os, socket, ssl, sys
from hashlib import sha256
from pathlib import Path
import httpx
from ais_client import APIError, Client
from ais_client.mcp import serve
from ais_client.verify import verify_certificate_offline

c = json.load(sys.stdin)
assert os.getuid() != 0 and os.getpid() == 1
status = Path('/proc/self/status').read_text()
assert 'CapEff:\t0000000000000000' in status and 'NoNewPrivs:\t1' in status
assert not Path('/var/run/docker.sock').exists() and not Path('/srv/keys').exists()
assert not any(k in os.environ for k in ('DATABASE_URL','AIS_DB_PASSWORD','AIS_API_KEY'))
assert not Path('/tmp/producer-marker').exists()
try:
    socket.getaddrinfo('db', 5432)
except socket.gaierror:
    pass
else:
    raise AssertionError('database network visible to worker')
try:
    with socket.create_connection((c['db_ip'], 5432), timeout=1):
        raise AssertionError('database port reachable from worker')
except OSError:
    pass
try:
    Path('/srv/write-probe').write_text('must fail')
except OSError:
    pass
else:
    raise AssertionError('worker root filesystem writable')

transport = httpx.HTTPTransport(verify=ssl.create_default_context(cadata=c['ca']))
with Client('https://api:8000',c['key'],transport=transport) as client:
    if c['op']=='revoked':
        try: client.capabilities()
        except APIError as exc: assert exc.status==401
        else: raise AssertionError('revoked key accepted')
        print(json.dumps({'revoked_denied':True}))
        sys.exit(0)
    identity=client.capabilities()
    assert identity['role']==c['role'] and identity['modules']==['verify']
    assert identity['key_id']==c['id'] and identity['organization']==c['org']
    def mcp(name,args):
        request={'jsonrpc':'2.0','id':1,'method':'tools/call',
                 'params':{'name':name,'arguments':args}}
        output=io.StringIO()
        serve(client,io.StringIO(json.dumps(request)+'\n'),output)
        return json.loads(output.getvalue())
    if c['op']=='prepare':
        result=client.verify.prepare(c['spec'])
    elif c['op']=='finalize':
        job=c['job']
        assert client.verify.finalize(job)['decision']=='accept'
        cert=client.verify.certificate(job)
        claims=verify_certificate_offline(cert,c['trust'],organization=c['org'],job_id=job,scope=c['scope'])['claims']
        assert claims['schema_version']=='ais.mission-certificate/3'
        result={'decision':'accept','certificate_verified':True}
    else:
        assert c['scope']['rule_version']==sha256(b'invoice: prefix required').hexdigest()
        artifact=c['artifact'].encode()
        event={'scope':c['scope'],'event_id':c['op'],'job_id':c['job'],
               'data':{'items':[{'item':'invoice','status':'success' if artifact.startswith(b'invoice:') else 'failure',
                                 'sha256':sha256(artifact).hexdigest()}]}}
        if c['op']=='observe':
            reply=mcp('ais_verify_observe',{'event':event})
            assert not reply.get('error') and not reply['result']['isError']
            result={'observed':True}
        else:
            try: client.verify.observe(event)
            except APIError as exc: assert exc.status==c['expected']
            else: raise AssertionError('unauthorized observation accepted')
            if c['role']=='agent':
                Path('/tmp/producer-marker').write_text('private')
            result={'denied':True}
print(json.dumps(result))
"""


def docker(*args, data=None, env=None, timeout=60, check=True):
    result = subprocess.run(
        ["docker", *args],
        input=data,
        text=True,
        capture_output=True,
        env=env,
        timeout=timeout,
        check=False,
    )
    if check and result.returncode:
        # Docker output can contain operator credentials. Keep diagnostics private.
        raise RuntimeError(f"Docker {args[0]} failed ({result.returncode})")
    return result.stdout.strip()


def run(server, client, postgres="postgres:17"):
    if not __debug__ or os.getenv("DOCKER_HOST") or os.getenv("DOCKER_CONTEXT"):
        raise RuntimeError("Use a local Docker context with assertions enabled")
    endpoint = docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
    if not endpoint.startswith(("npipe:////./pipe/", "unix:///")):
        raise RuntimeError("Local Docker only")
    prefix = "aispilot" + uuid4().hex[:12]
    dbnet, appnet = prefix + "dbnet", prefix + "appnet"
    db, api, keys = prefix + "db", prefix + "api", prefix + "keys"
    env = dict(
        os.environ,
        POSTGRES_DB="suite",
        POSTGRES_PASSWORD=secrets.token_hex(24),
        AIS_DB_PASSWORD=secrets.token_hex(24),
        AIS_RUNTIME_PASSWORD=secrets.token_hex(24),
    )
    confinement = [
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--pids-limit=64",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,nodev,size=16m",
    ]
    with ExitStack() as stack:
        docker("volume", "create", keys)
        stack.callback(docker, "volume", "rm", keys, check=False)
        for network in (dbnet, appnet):
            docker("network", "create", "--internal", network)
            stack.callback(docker, "network", "rm", network, check=False)
        docker(
            "run",
            "-d",
            "--name",
            db,
            "--network",
            dbnet,
            "--network-alias",
            "db",
            "--env",
            "POSTGRES_DB",
            "--env",
            "POSTGRES_PASSWORD",
            "--env",
            "AIS_DB_PASSWORD",
            "--env",
            "AIS_RUNTIME_PASSWORD",
            "--env",
            "POSTGRES_INITDB_ARGS=--locale=C --encoding=UTF8",
            postgres,
            env=env,
        )
        stack.callback(docker, "rm", "-fv", db, check=False)
        for _ in range(60):
            if "accepting connections" in docker(
                "exec", db, "pg_isready", "-h", "127.0.0.1", check=False
            ):
                break
            time.sleep(1)
        else:
            raise RuntimeError("Disposable PostgreSQL not ready")
        sql_path = Path(__file__).resolve().parents[1] / "infrastructure/postgres/01-suite.sql"
        docker(
            "exec",
            "-i",
            db,
            "psql",
            "-U",
            "postgres",
            "-d",
            "suite",
            "-v",
            "ON_ERROR_STOP=1",
            data=sql_path.read_text() + "\n\\getenv runtime_password AIS_RUNTIME_PASSWORD\n"
            "CREATE ROLE ais_runtime LOGIN PASSWORD :'runtime_password' NOSUPERUSER NOBYPASSRLS;\n"
            "GRANT CONNECT ON DATABASE suite TO ais_runtime;\n"
            "GRANT USAGE ON SCHEMA public TO ais_runtime;\n",
        )

        def operator(*args):
            return docker(
                "run",
                "--rm",
                "--network",
                dbnet,
                "--env",
                "AIS_DB_PASSWORD",
                "--env",
                "AIS_SIGNING_KEY_DIR=/srv/keys",
                "--mount",
                f"source={keys},target=/srv/keys",
                server,
                *args,
                env=env,
            )

        identities = json.loads(operator("python", "-c", SEED))
        runtime_env = dict(
            os.environ,
            DATABASE_URL="postgresql+psycopg://ais_runtime:"
            + env["AIS_RUNTIME_PASSWORD"]
            + "@db/suite",
        )
        docker(
            "create",
            "--name",
            api,
            "--network",
            dbnet,
            "--env",
            "DATABASE_URL",
            "--env",
            "AIS_SIGNING_KEY_DIR=/srv/keys",
            "--mount",
            f"source={keys},target=/srv/keys,readonly",
            *confinement,
            server,
            "python",
            "-c",
            API_START,
            env=runtime_env,
        )
        stack.callback(docker, "rm", "-fv", api, check=False)
        docker("network", "connect", "--alias", "api", appnet, api)
        docker("start", api)
        for _ in range(60):
            ready = docker(
                "exec",
                api,
                "python",
                "-c",
                "import ssl,urllib.request; print(urllib.request.urlopen('https://api:8000/v1/ready',context=ssl.create_default_context(cafile='/tmp/pilot.crt'),timeout=2).status)",
                check=False,
            )
            if ready == "200":
                break
            time.sleep(1)
        else:
            raise RuntimeError("Disposable TLS API not ready")
        ca = docker("exec", api, "cat", "/tmp/pilot.crt") + "\n"
        db_ip = json.loads(docker("inspect", db))[0]["NetworkSettings"]["Networks"][dbnet][
            "IPAddress"
        ]
        assert (
            docker(
                "exec",
                api,
                "python",
                "-c",
                "from backend.core import engine; from sqlalchemy import text; c=engine.connect(); print(c.scalar(text('SELECT current_user')))",
            )
            == "ais_runtime"
        )

        def worker(who, op, **fields):
            kid, key = identities[who]
            cfg = dict(
                id=kid,
                key=key,
                ca=ca,
                db_ip=db_ip,
                role="observer" if who == "foreign" else who,
                org="other" if who == "foreign" else "pilot",
                op=op,
                **fields,
            )
            msg = docker(
                "run",
                "--rm",
                "-i",
                "--network",
                appnet,
                *confinement,
                "--memory=256m",
                "--log-driver=none",
                "--entrypoint",
                "python",
                client,
                "-c",
                WORKER,
                data=json.dumps(cfg),
            )
            return json.loads(msg)

        from hashlib import sha256

        rule = sha256(b"invoice: prefix required").hexdigest()
        prepared = worker(
            "manager",
            "prepare",
            spec={
                "request_id": "pilot",
                "revision": "r1",
                "observer": identities["observer"][0],
                "criterion_sha256": rule,
                "criteria_items": ["invoice"],
            },
        )
        scope = {"job": prepared["id"], "scope": prepared["scope"]}
        assert worker("agent", "producer", expected=403, artifact="invoice: forged", **scope)[
            "denied"
        ]
        assert worker("foreign", "foreign", expected=404, artifact="invoice: foreign", **scope)[
            "denied"
        ]
        assert worker("observer", "observe", artifact="invoice: independently measured", **scope)[
            "observed"
        ]
        trust = json.loads(
            docker("exec", api, "python", "-m", "backend.admin", "trust-export", "pilot")
        )
        result = worker("manager", "finalize", trust=trust, **scope)
        operator("python", "-m", "backend.admin", "revoke", identities["observer"][0])
        assert worker("observer", "revoked")["revoked_denied"]
        assert result["certificate_verified"]
        return result | {
            "isolated_workers": 6,
            "runtime_nonowner": True,
            "revoked_denied": True,
            "foreign_denied": True,
            "producer_denied": True,
            "database_network_hidden": True,
            "database_port_unreachable": True,
            "read_only_root": True,
            "tls_verified": True,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("server", help="Local AIS topology image")
    parser.add_argument("client", help="Local AIS client image")
    parser.add_argument("--postgres", default="postgres:17", help="Local PostgreSQL image")
    args = parser.parse_args()
    print(json.dumps(run(args.server, args.client, args.postgres), indent=2))
