import json
from base64 import b64decode, b64encode
from hashlib import sha256

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from securesystemslib.dsse import Envelope

from backend import attestations as dsse


def test_standard_vectors():
    # RFC 8032 section 7.1, test 1, plus the DSSE protocol's HelloWorld example.
    public = bytes.fromhex("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a")
    sig = bytes.fromhex(
        "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
        "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"
    )
    Ed25519PublicKey.from_public_bytes(public).verify(sig, b"")
    assert (
        Envelope(b"hello world", "http://example.com/HelloWorld", {}).pae()
        == b"DSSEv1 29 http://example.com/HelloWorld 11 hello world"
    )


SCOPE = {"revision": "r1", "data_version": "d", "rule_version": "v1"}


def mission(api, *, scope=SCOPE, proof=True, cap=None):
    job = api("POST", "jobs", {"items": {"a": 1}, "scope": scope})["id"]
    api("POST", "contracts", {"job_id": job, "maximum_cost_micros": cap})
    if proof:
        data = {"items": [{"item": "a", "status": "success", "sha256": "a" * 64}]}
        api(
            "POST",
            "events",
            {"job_id": job, "event_id": "ev", "scope": scope, "data": data},
            "observer",
        )
    return "jobs/" + job


def issuer(org, state="active"):
    private = Ed25519PrivateKey.generate()
    record = {
        "organization": org,
        "public_key": private.public_key().public_bytes_raw().hex(),
        "state": state,
    }
    return private, record


@pytest.fixture
def config(api, monkeypatch):
    from backend.modules import certification as service

    private, record = issuer(api.org)
    setup = {"private": private, "keys": [record]}
    monkeypatch.setattr(service, "signing_key", lambda: setup["private"])
    monkeypatch.setattr(service, "trust_registry", lambda: dsse.Registry(keys=setup["keys"]))
    return setup


def test_disabled_and_replay(api, monkeypatch, tmp_path):
    from backend import missions

    monkeypatch.delenv("AIS_CERTIFICATE_TRUST_FILE", raising=False)
    monkeypatch.delenv("AIS_SIGNING_KEY_FILE", raising=False)
    root = mission(api)
    path = root + "/certificate/export"
    api("POST", path, code=409)
    api("POST", root + "/close")
    api("POST", path, code=503)
    private, record = issuer(api.org)
    # Read a synthetic key from memory and a public trust document from a test fixture.
    trust = tmp_path / "registry.json"
    trust.write_text(json.dumps({"keys": [record]}))
    monkeypatch.setenv("AIS_CERTIFICATE_TRUST_FILE", str(trust))
    api("POST", path, code=503)
    from pathlib import Path

    from backend.modules import certification as service

    read = Path.read_bytes
    monkeypatch.setenv("AIS_SIGNING_KEY_FILE", "ephemeral.pem")

    def fixture_read(self):
        if self == Path("ephemeral.pem"):
            return private.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
        return read(self)

    monkeypatch.setattr(service.Path, "read_bytes", fixture_read)
    signed = api("POST", path)
    assert api("POST", root + "/certificate/verify", signed)["current_validity"] == "current"
    monkeypatch.setattr(missions, "verdict", lambda *a, **kw: ["unexpected"])
    api("POST", path, code=409)
    assert api("POST", root + "/certificate/verify", signed)["current_validity"] == "inconsistent"


def test_binding_and_revocation(api, config):
    root = mission(api)
    api("POST", root + "/close")
    original = api("GET", root + "/replay")
    path = root + "/certificate"
    api("POST", path + "/export", role="reader", code=403)
    api("POST", path + "/export", modules=("contracts",), code=403)
    signed = api("POST", path + "/export")
    job = root.split("/")[1]
    expected = {"organization": api.org, "job_id": job, "scope": SCOPE}
    trust = dsse.Registry(keys=config["keys"])
    result = dsse.verify(signed, trust, **expected)
    assert result["signature_valid"] and result["current_validity"] == "unknown"
    claims = result["claims"]
    assert claims["snapshot_digest"] == original["digest"]
    assert claims["decision"] == "accept" and claims["event_count"] == "1"
    assert claims["key_id"] == sha256(config["private"].public_key().public_bytes_raw()).hexdigest()
    assert "private" not in json.dumps(signed)
    for wrong in (
        {"scope": None},
        {"scope": SCOPE | {"revision": "r2"}},
        {"job_id": "other"},
        {"organization": "other"},
    ):
        with pytest.raises(ValueError):
            dsse.verify(signed, trust, **(expected | wrong))
    payload = json.loads(b64decode(signed["payload"]))
    bad = b64encode(json.dumps(payload | {"decision": "reject"}).encode()).decode()
    for changed in (
        {"payload": bad},
        {"payloadType": "other"},
        {"signatures": signed["signatures"] * 2},
        {"signatures": [{**signed["signatures"][0], "keyid": "0" * 64}]},
        {"signatures": [{**signed["signatures"][0], "sig": b64encode(bytes(64)).decode()}]},
    ):
        api("POST", path + "/verify", signed | changed, code=422)
    api("POST", path + "/verify", signed, tenant="other", code=404)
    api("POST", root + "/revoke-certificate", {"reason": "obsolete"})
    current = api("POST", path + "/verify", signed)
    assert current["signature_valid"] and current["current_validity"] == "revoked"
    assert dsse.verify(signed, trust, **expected)["current_validity"] == "unknown"
    api("POST", path + "/export", code=409)
    assert api("GET", root + "/replay") == original


def test_rotation(api, config):
    root = mission(api, scope=None, proof=False)
    api("POST", root + "/close")
    path = root + "/certificate"
    signed = api("POST", path + "/export")
    assert api("POST", path + "/verify", signed)["claims"]["decision"] == "reject"
    old = config["keys"][0]
    old["state"] = "retired"
    api("POST", path + "/export", code=503)
    new, new_record = issuer(api.org)
    config["private"] = new
    api("POST", path + "/export", code=503)
    config["keys"].append(new_record)
    latest = api("POST", path + "/export")
    assert api("POST", path + "/verify", latest)["current_validity"] == "current"
    assert api("POST", path + "/verify", signed)["current_validity"] == "unknown"
    old["state"] = "revoked"
    assert api("POST", path + "/verify", signed)["current_validity"] == "revoked"
    config["keys"] = [new_record]
    api("POST", path + "/verify", signed, code=422)


def test_offline_python_and_typescript(api, config, tmp_path):
    import subprocess
    import sys
    from pathlib import Path

    root = mission(api)
    api("POST", root + "/close")
    signed = api("POST", root + "/certificate/export")
    expected = {"organization": api.org, "job_id": root.split("/")[1], "scope": SCOPE}
    trust = {"keys": config["keys"]}
    from ais_client.verify import verify_certificate_offline

    from scripts.sdk_verifier import OUT, generate

    assert OUT.read_text(encoding="utf-8") == generate()
    reference = dsse.verify(signed, dsse.Registry.model_validate(trust), **expected)
    assert verify_certificate_offline(signed, trust, **expected) == reference
    registry = tmp_path / "registry.json"
    document = tmp_path / "certificate.json"
    registry.write_text(json.dumps(trust))
    document.write_text(json.dumps(signed))
    script = Path(dsse.__file__).resolve()
    cli = subprocess.check_output(
        [
            sys.executable,
            "-I",
            str(script),
            str(document),
            "--trust",
            str(registry),
            "--job",
            expected["job_id"],
            "--organization",
            api.org,
            "--scope",
            json.dumps(SCOPE),
        ],
        cwd=tmp_path,
        timeout=15,
    )
    assert json.loads(cli) == reference
    result = subprocess.check_output(
        ["node", "sdk/typescript/test/interop.mjs"],
        input=json.dumps({"doc": signed, "trust": trust, "expected": expected}).encode(),
        timeout=15,
    )
    assert json.loads(result) == reference


def test_schemas():
    from pathlib import Path

    for name, model in [
        ("dsse", dsse.SignedCertificate),
        ("certificate", dsse.Claims),
        ("trust", dsse.Registry),
    ]:
        assert (
            json.loads(Path(f"schemas/{name}-v1.json").read_text(encoding="utf-8"))
            == model.model_json_schema()
        )


def test_signature_never_upgrades_a_pending_budget(api, config):
    root = mission(api, cap=100)
    charge = {
        "charge_id": "usage",
        "category": "tool",
        "amount_micros": 10,
        "attempt": "one",
        "basis": "billed",
        "outcome": "success",
    }
    api(
        "POST",
        "events",
        {
            "job_id": root.split("/")[1],
            "event_id": "fee",
            "scope": SCOPE,
            "data": {"charges": [charge]},
        },
        "observer",
    )
    api("POST", root + "/close")
    path = root + "/certificate"
    signed = api("POST", path + "/export")
    result = api("POST", path + "/verify", signed)
    assert result["current_validity"] == "current"
    assert result["claims"]["decision"] == "pending"
    assert result["claims"]["cost_upper_micros"] is None
    assert result["claims"]["rules"]["maximum_cost_micros"] == "100"
    config["keys"].append(config["keys"][0])
    api("POST", path + "/export", code=503)
    api("POST", path + "/verify", signed, code=422)
