"""Python SDK against the real API in process: from signup to every product, as an external developer."""

from hashlib import sha256
from uuid import uuid4

import httpx
import pytest
from ais_client import AccountClient, APIError, Client
from fastapi.testclient import TestClient

URL = "http://127.0.0.1"
DIGEST = "a" * 64


class Bridge(httpx.BaseTransport):
    """Sends the SDK's real HTTP requests to the ASGI app, without a network socket."""

    def __init__(self, client):
        self.client = client

    def handle_request(self, request):
        r = self.client.request(
            request.method,
            request.url.raw_path.decode(),
            content=request.content,
            headers=dict(request.headers),
        )
        return httpx.Response(r.status_code, headers=r.headers, content=r.content)


@pytest.fixture
def transport(db, monkeypatch):
    monkeypatch.setenv("AIS_DEV_MODE", "1")
    from backend.main import app

    with TestClient(app) as client:
        yield Bridge(client)


def test_management_sdk(transport, monkeypatch, tmp_path):
    from backend.admin import run

    tmp_path.chmod(0o700)
    monkeypatch.setenv("AIS_SIGNING_KEY_DIR", str(tmp_path))
    monkeypatch.setenv("AIS_SIGNING_RING", uuid4().hex)
    run(["signing-key", "init"])
    password = "test account password"
    with (
        AccountClient(URL, transport=transport) as owner,
        AccountClient(URL, transport=transport) as member,
    ):
        for client in (owner, member):
            email = f"member-{uuid4().hex[:12]}@example.test"
            out = client.signup(email, password, "Temporary team")
            client.verify_email(out["email_verification"]["token"])
            if client is owner:
                org = out["organization"]["id"]
        assert owner.change_password(password, "different test password")["ok"]
        assert owner.trust(org)["keys"][0]["organization"] == org
        assert owner.change_plan(org, "free")["plan"] == "free"
        with pytest.raises(APIError) as paid:
            owner.change_plan(org, "team")
        assert paid.value.status == 402
        invitation = owner.invite(org, email)
        member.accept_invitation(invitation["invitation"]["token"])
        user = member.me()["user"]["id"]
        assert owner.change_role(org, user, "viewer")["role"] == "viewer"
        assert owner.remove_member(org, user)["removed"] == user
        with pytest.raises(APIError) as denied:
            member.trust(org)
        assert denied.value.status == 404
        assert owner.logout()["ok"]
        assert "Authorization" not in owner._http.headers


def test_transfer_recheck_bytes(transport):
    from backend.core import issue

    _, key = issue(uuid4().hex, "manager", ["transfers"])
    versions = {
        "a": dict.fromkeys(
            ("inputs", "code", "rule", "tool", "parameters", "configuration"), DIGEST
        )
        | {"parents": {}, "deterministic": True}
    }
    with Client(URL, key, transport=transport) as c:
        transfer = c.transfers.export(
            {
                "goal": "resume",
                "dependencies": {"a": [], "b": ["a"]},
                "completed": ["a"],
                "versions": versions,
                "artifacts": {"a": sha256(b"ok").hexdigest()},
            }
        )["id"]
        for content, expected in [(None, []), ({"a": b"bad"}, []), ({"a": b"ok"}, ["a"])]:
            out = c.transfers.revalidate(
                transfer, current=versions, authorized=["a"], contents=content
            )
            assert out["reusable"] == expected


def test_external_developer_journey(transport):
    with AccountClient(URL, transport=transport) as account:
        out = account.signup(
            f"sdk-{uuid4().hex[:10]}@example.test", "a long enough passphrase", "SDK Co"
        )
        account.verify_email(out["email_verification"]["token"])
        org = out["organization"]["id"]
        modules = [
            "coverage",
            "contracts",
            "economics",
            "failures",
            "datasets",
            "transfers",
            "experiments",
            "knowledge",
        ]
        secret = account.create_api_key(org, name="sdk", role="manager", modules=modules)["key"]
        reader = account.create_api_key(org, name="ro", role="reader", modules=modules)

    with Client(URL, secret, transport=transport) as c:
        failure = c.failures.record(
            task="pdf", environment="linux", model="m", method="ocr", cause="empty"
        )
        assert c.failures.list()["items"][0]["id"] == failure["id"]
        assert c.failures.statistics(environment="linux")["risk"]["mean"] is None

        dataset = c.datasets.register(b"abc", source="lab", license="MIT", personal_data=False)[
            "id"
        ]
        c.datasets.add_version(dataset, b"abcd", transformation="append")
        assert c.datasets.verify(dataset, b"abcd")["matches"]
        assert not c.datasets.verify(dataset, b"zzz")["matches"]
        assert len(c.datasets.lineage(dataset)) == 2
        content = b"\x00" * 65536 + b"\xffabc"
        c.datasets.add_version(dataset, content, transformation="binary")
        proof = c.datasets.fingerprint_stream(content, index=1)
        assert proof["bytes"] == len(content)
        for block, expected in ((content[65536:], True), (b"\x00abc", False)):
            assert (
                c.datasets.verify_block(dataset, block, index=1, path=proof["path"], version=3)[
                    "matches"
                ]
                is expected
            )

        manifest = {
            "goal": "convert",
            "dependencies": {"one": [], "two": ["one"]},
            "completed": ["one"],
            "artifacts": {"one": DIGEST},
        }
        assert c.transfers.validate(manifest)["ready"] == ["two"]
        stored = c.transfers.export(manifest)
        assert c.transfers.get(stored["id"])["manifest_sha256"] == stored["manifest_sha256"]

        spec = {
            "hypothesis": "h",
            "code_sha256": DIGEST,
            "image_sha256": DIGEST,
            "model": "v1",
            "dataset_sha256": DIGEST,
            "seed": 1,
        }
        experiment = c.experiments.create(spec)["id"]
        c.experiments.add_artifact(experiment, name="plot", sha256=DIGEST)
        assert c.experiments.compare(experiment)["status"] == "insufficient_data"

        source = c.knowledge.create(source="lab", version="v1", ttl_seconds=3600)["id"]
        assert c.knowledge.status(source)["usable"]
        assert c.knowledge.status(source, source_version="v2")["status"] == "revalidate"
        c.knowledge.invalidate(source)
        assert not c.knowledge.status(source)["usable"]

        job = c.create_job({f"i{n}": 1 for n in range(50)}, "audit")["id"]
        c.create_contract(
            job, minimum_coverage="0.9", certification={"mode": "statistical", "risk_limit": "0.05"}
        )
        plan = c.audit(job, unit_cost_micros=2000)["plan"]
        assert plan["exhaustive"]["checks"] == 50 and plan["guarantee"] == "statistical"
        assert c.start_audit(job)["state"] == "continue"
        with pytest.raises(APIError) as error:
            c.start_audit(job)
        assert (error.value.status, error.value.code) == (409, "audit_started")

    with Client(URL, reader["key"], transport=transport) as ro, pytest.raises(APIError) as error:
        ro.failures.record(task="x", environment="linux", model="m", method="ocr", cause="c")
    assert error.value.code == "role_forbidden"
