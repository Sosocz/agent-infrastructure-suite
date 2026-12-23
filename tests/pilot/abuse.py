"""Abuse a running pilot from one address while a customer works from another one. Needs the test image.

    python tests/pilot/abuse.py [report.json]

Fixed before the first run: every flood is refused with 429 (or a closed connection), no answer is a 5xx, and the
customer, at five requests per second, gets no refusal and a 95th percentile under one second during each attack.
"""

import json
import os
import secrets
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from pathlib import Path

import httpx

SECONDS = 8


def flood(threads, request, seconds=SECONDS):
    """As many requests as the threads can send. Returns answers by status and per second."""
    seen, end = Counter(), time.monotonic() + seconds

    def run():
        with httpx.Client(timeout=30) as http:
            while time.monotonic() < end:
                try:
                    seen[str(request(http).status_code)] += 1
                except httpx.HTTPError as exc:
                    seen[type(exc).__name__] += 1

    pool = [threading.Thread(target=run) for _ in range(threads)]
    for t in pool:
        t.start()
    for t in pool:
        t.join()
    return dict(seen)


def attack(name, url, keys):
    host = url.split("//")[1]
    if name == "anonymous":
        return flood(16, lambda h: h.get(url + "/v1/plans"))
    if name == "invented_keys":
        return flood(
            16,
            lambda h: h.get(
                url + "/v1/jobs", headers={"X-API-Key": "ais_" + secrets.token_hex(24)}
            ),
        )
    if name == "one_key":
        return flood(16, lambda h: h.get(url + "/v1/capabilities", headers={"X-API-Key": keys[0]}))
    if name == "one_organization":
        return flood(
            16,
            lambda h: h.get(url + "/v1/capabilities", headers={"X-API-Key": secrets.choice(keys)}),
        )
    if name == "passwords":
        login = {"email": "owner@atlas.example"}
        return flood(
            8,
            lambda h: h.post(
                url + "/v1/account/login", json=login | {"password": secrets.token_hex(12)}
            ),
        )
    if name == "large_body":
        body = b"x" * (20 << 20)
        return flood(
            2, lambda h: h.post(url + "/v1/jobs", content=body, headers={"X-API-Key": keys[0]})
        )
    # slow_connections: 400 clients that never finish their request
    context, held, closed = ssl.create_default_context(), [], 0
    for _ in range(400):
        s = context.wrap_socket(socket.create_connection((host, 443), 10), server_hostname=host)
        s.sendall(f"GET /v1/ready HTTP/1.1\r\nHost: {host}\r\nX-Slow: ".encode())
        held.append(s)
    time.sleep(13)
    for s in held:
        s.settimeout(0.05)
        try:
            data = s.recv(400)
            closed += not data or b" 408 " in data or b" 400 " in data
        except TimeoutError:
            pass
        except OSError:
            closed += 1
    return {"opened": len(held), "closed_by_server": closed}


def customer(url, key):
    """Five requests per second until the file /letters/stop appears."""
    times, seen = [], Counter()
    with httpx.Client(timeout=30) as http:
        while not Path("/letters/stop").exists():
            began = time.perf_counter()
            try:
                status = http.get(url + "/v1/jobs?limit=5", headers={"X-API-Key": key}).status_code
            except httpx.HTTPError as exc:
                status = type(exc).__name__
            times.append((time.perf_counter() - began) * 1000)
            seen[str(status)] += 1
            time.sleep(max(0, 0.2 - times[-1] / 1000))
    times.sort()
    pick = lambda q: round(times[int(len(times) * q)], 1)
    return {
        "status": dict(seen),
        "ms_p50": pick(0.5),
        "ms_p95": pick(0.95),
        "ms_max": round(times[-1], 1),
    }


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "infrastructure/pilot"))
    import pilot

    values, root = pilot.settings(), Path(__file__).resolve().parents[2]
    url = f"https://{values['AIS_API_HOST']}"
    folder = Path(tempfile.mkdtemp(prefix="ais-abuse-"))
    authority = pilot.output(
        "exec", "-T", "proxy", "cat", "/data/caddy/pki/authorities/local/root.crt"
    )
    (folder / "authority.crt").write_text(authority + "\n")
    issue = lambda org: json.loads(pilot.admin_command("issue", org, "manager", "coverage"))["key"]
    marker = secrets.token_hex(4)
    good, keys = issue("calm" + marker), [issue("noisy" + marker) for _ in range(6)]

    def container(*args):
        return subprocess.Popen(
            [
                "docker",
                "run",
                "--rm",
                "--init",
                "--network",
                "ais-pilot_edge",
                "-v",
                f"{folder}:/letters",
            ]
            + [
                "-v",
                f"{root / 'tests/pilot'}:/work/tests/pilot:ro",
                "-e",
                "SSL_CERT_FILE=/letters/authority.crt",
            ]
            + [
                os.getenv("AIS_TEST_IMAGE", "ais-tests"),
                "python",
                "-m",
                "tests.pilot.abuse",
                "--inside",
                *args,
            ],
            stdout=subprocess.PIPE,
            text=True,
        )

    report, fine = {}, True
    attacks = ["none", "anonymous", "invented_keys", "one_key", "one_organization"]
    for name in [*attacks, "passwords", "large_body", "slow_connections"]:
        (folder / "stop").unlink(missing_ok=True)
        calm = container("customer", url, good)
        time.sleep(1.5)
        if name == "none":
            time.sleep(SECONDS)
            hit = {}
        else:
            hit = json.loads(container(name, url, *keys).communicate(timeout=120)[0])
        (folder / "stop").touch()
        seen = json.loads(calm.communicate(timeout=60)[0])
        calm_ok = set(seen["status"]) == {"200"} and seen["ms_p95"] < 1000
        if name == "slow_connections":
            stopped = hit["closed_by_server"] == hit["opened"]
        elif name == "large_body":
            stopped = not any(s.startswith(("2", "5")) for s in hit)
        else:
            stopped = name == "none" or ("429" in hit and not any(s.startswith("5") for s in hit))
        report[name] = {"attack": hit, "customer": seen, "ok": stopped and calm_ok}
        fine &= stopped and calm_ok
        print("OK  " if stopped and calm_ok else "FAIL", name, json.dumps(report[name]), flush=True)
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(json.dumps(report, indent=1) + "\n", newline="\n")
    return not fine


if __name__ == "__main__":
    if sys.argv[1:2] == ["--inside"]:
        _, _, what, address, *secret_keys = sys.argv
        out = (
            customer(address, secret_keys[0])
            if what == "customer"
            else attack(what, address, secret_keys)
        )
        print(json.dumps(out))
    else:
        sys.exit(main())
