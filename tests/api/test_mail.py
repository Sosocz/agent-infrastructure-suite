from email import policy
from email.parser import BytesParser
from uuid import uuid4

from tests.api.test_accounts import PASSWORD, signup


def test_file_delivery(web, tmp_path, monkeypatch, caplog):
    tmp_path.chmod(0o700)
    monkeypatch.setenv("AIS_MAIL_BACKEND", "file")
    monkeypatch.setenv("AIS_MAIL_DIR", str(tmp_path))
    email = f"mail-{uuid4().hex}@example.test"
    result = web(
        "POST", "account/signup", {"email": email, "password": PASSWORD, "organization": "test"}
    )
    assert result["email_verification"] == {"delivery": "queued"}
    (path,) = tmp_path.glob("*.eml")
    msg = BytesParser(policy=policy.default).parsebytes(path.read_bytes())
    token = msg.get_content().splitlines()[2]
    assert str(msg["To"]) == email and token.startswith("ais_tok_")
    assert token not in caplog.text
    web("POST", "account/verify-email", {"token": token})
    web("POST", "account/verify-email", {"token": token}, code=400)
    monkeypatch.setenv("AIS_DEV_MODE", "0")
    org = result["organization"]["id"]
    out = web(
        "POST",
        f"orgs/{org}/invitations",
        {"email": "nobody@example.test"},
        session=result["session_token"],
    )
    assert out["invitation"] == {"delivery": "operator_required"} and list(
        tmp_path.glob("*.eml")
    ) == [path]


def test_transport_stub_and_redaction(web, monkeypatch, tmp_path, caplog):
    from backend import mail

    _, owner, org = signup(web)
    secret_file = tmp_path / "test-only"
    secret_file.write_text("test-only-fake")
    monkeypatch.setenv("AIS_MAIL_BACKEND", "smtp")
    monkeypatch.setenv("AIS_MAIL_FROM", "noreply@example.test")
    monkeypatch.setenv("AIS_SMTP_HOST", "mail.example.test")
    monkeypatch.setenv("AIS_SMTP_PASSWORD_FILE", str(secret_file))
    monkeypatch.setenv("AIS_SMTP_USER", "test")
    delivered = []

    class Fake:
        def __init__(self, host, port, **kw):
            assert host == "mail.example.test" and port == 465 and kw["context"].check_hostname

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def login(self, user, password):
            assert password == "test-only-fake"

        def send_message(self, msg, *, from_addr, to_addrs):
            assert from_addr == "noreply@example.test"
            delivered.append((to_addrs, msg.get_content()))
            raise OSError(msg.get_content())

    monkeypatch.setattr(mail.smtplib, "SMTP_SSL", Fake)
    result = web(
        "POST", f"orgs/{org}/invitations", {"email": "invited@example.test"}, session=owner
    )
    assert result["invitation"] == {"delivery": "queued"}
    assert delivered[0][0] == ["invited@example.test"] and "ais_tok_" in delivered[0][1]
    assert "delivery failed" in caplog.text
    for secret in ("ais_tok_", "invited@example.test", "test-only-fake"):
        assert secret not in caplog.text
