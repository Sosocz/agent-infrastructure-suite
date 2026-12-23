"""Exercise the built Next.js HTML form against FastAPI and local test PostgreSQL."""

import os
import socket
import subprocess
import time
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
from uuid import uuid4

import httpx

from demos.loopback import local_server


class ActionForm(HTMLParser):
    def __init__(self, field):
        super().__init__()
        self.field = field
        self.max_lengths = {}
        self.fields = None
        self.actions = None

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "form":
            self.fields = {}
        if self.fields is None or tag not in ("input", "textarea"):
            return
        name = values.get("name", "")
        if "maxlength" in values:
            self.max_lengths[name] = int(values["maxlength"])
        if name.startswith("$ACTION"):
            self.fields[name] = values.get("value", "")
        elif name == self.field:
            self.actions = self.fields

    def handle_endtag(self, tag):
        if tag == "form":
            self.fields = None


def check(api, browser):
    path = "/app/missions/new"
    resp = (
        api.post(
            "/v1/account/signup",
            json={
                "email": f"portal-{uuid4().hex}@example.test",
                "password": uuid4().hex,
                "organization": "Portal integration",
            },
        )
        .raise_for_status()
        .json()
    )
    token, org = resp["session_token"], resp["organization"]["id"]
    api.headers["Authorization"] = f"Bearer {token}"
    api.post(
        "/v1/account/verify-email", json={"token": resp["email_verification"]["token"]}
    ).raise_for_status()
    browser.cookies.update({"ais_session": token, "ais_org": org})
    headers = {"X-AIS-Organization": org}

    def submit(**fields):
        parser = ActionForm("items")
        parser.feed(browser.get(path).raise_for_status().text)
        assert parser.actions, "Missing server action"
        data = (
            parser.actions
            | {
                "name": "Contracts",
                "items": "one\ntwo\ncritical,4",
                "critical": "critical",
                "mode": "statistical",
                "risk_limit": "0.05",
                "minimum_coverage": "0.5",
            }
            | fields
        )
        return browser.post(
            path,
            headers={"Origin": str(browser.base_url).rstrip("/")},
            files={k: (None, v) for k, v in data.items()},
        )

    def jobs():
        return api.get("/v1/jobs", headers=headers).raise_for_status().json()

    for invalid in (
        {},
        {"consent": "on", "risk_limit": ""},
        {"mode": "unknown"},
        {"consent": "on", "items": "one,2\ntwo\ncritical,4"},
    ):
        assert submit(**invalid).status_code == 200
        assert jobs() == []
    for mode in ("exhaustive", "statistical"):
        result = submit(mode=mode, **({"consent": "on"} if mode == "statistical" else {}))
        assert result.status_code == 303, result.status_code
        job = result.headers["location"].split("/")[-1]
        report = api.get(f"/v1/contracts/{job}/report", headers=headers).raise_for_status().json()
        assert bool(report.get("certification")) == (mode == "statistical")
    assert len(jobs()) == 2
    assert api.get(f"/v1/orgs/{org}/usage").raise_for_status().json()["requests"] == 2
    upload_check(api, browser, headers, org)
    form = ActionForm("items")
    form.feed(browser.get(path).raise_for_status().text)
    assert form.max_lengths["name"] == 100
    api.post("/v1/account/logout").raise_for_status()
    print(
        "Portal HTML: four invalid submissions left no jobs, two contract modes, two metered writes."
    )


def upload_check(api, browser, headers, org):
    path = "/app/datasets"
    content = bytes(range(256)) * 16384

    def submit(data):
        form = ActionForm("file")
        form.feed(browser.get(path).raise_for_status().text)
        assert form.actions
        fields = form.actions | {"source": "synthetic", "license": "MIT"}
        return browser.post(
            path,
            headers={"Origin": str(browser.base_url).rstrip("/")},
            files={k: (None, v) for k, v in fields.items()} | {"file": ("sample.bin", data)},
        )

    before = api.get(f"/v1/orgs/{org}/usage").raise_for_status().json()["requests"]
    rejected = submit(content + b"x")
    assert rejected.status_code == 200 and "Files above" in rejected.text, rejected.status_code
    assert api.get(f"/v1/orgs/{org}/usage").raise_for_status().json()["requests"] == before
    result = submit(content)
    assert result.status_code == 303, result.status_code
    dataset = result.headers["location"].split("/")[-1]
    response = api.get(f"/v1/datasets/{dataset}/passport", headers=headers).raise_for_status()
    fingerprint = response.json()["versions"][0]["fingerprint"]
    assert fingerprint["sha256"] == sha256(content).hexdigest()
    assert fingerprint["bytes"] == len(content)
    print("Portal HTML: verified 4 MiB by SHA-256, one extra byte rejected without a charge.")


def main():
    server = Path("apps/dashboard/.next/standalone/apps/dashboard/server.js")
    if not server.exists():
        raise SystemExit("Build the dashboard first.")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    os.environ.update(AIS_DEV_MODE="1", AIS_MAIL_BACKEND="disabled")
    with local_server() as base:
        env = {
            k: v
            for k, v in os.environ.items()
            if k.upper() in {"SYSTEMROOT", "PATH", "TEMP", "TMP", "WINDIR"}
        }
        env.update(
            HOSTNAME="127.0.0.1",
            PORT=str(port),
            AIS_API_URL=base,
            AIS_PORTAL_INSECURE_COOKIES="1",
            NEXT_TELEMETRY_DISABLED="1",
        )
        proc = subprocess.Popen(["node", str(server)], env=env, stdout=subprocess.DEVNULL)
        try:
            with (
                httpx.Client(base_url=base, trust_env=False) as api,
                httpx.Client(
                    base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=20
                ) as browser,
            ):
                for _ in range(100):
                    if proc.poll() is not None:
                        raise RuntimeError("Next startup failed")
                    try:
                        browser.get("/").raise_for_status()
                        break
                    except httpx.ConnectError:
                        time.sleep(0.1)
                else:
                    raise RuntimeError("Next startup timed out")
                check(api, browser)
        finally:
            proc.terminate()
            proc.wait(timeout=10)


if __name__ == "__main__":
    main()
