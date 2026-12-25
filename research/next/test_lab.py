"""The declarative pages and the local service.

python -m pytest research/next/test_lab.py -q
"""

import http.client
import json
import shutil
from threading import Thread

import catalogue
import host
import pytest
import serve


def test_every_page_points_to_existing_numbers_and_every_example_runs():
    built = catalogue.build()
    assert not built["skipped"] and {p.name for p in host.BRICKS.iterdir()} <= {
        p["id"] for p in built["pages"]
    }
    wanted = json.loads((catalogue.HERE / "hypotheses.json").read_text(encoding="utf-8"))
    assert built["hypotheses"] == wanted  # none refused, no link to a missing page
    for page in built["pages"]:
        for example in page.get("examples", []):
            result = host.run(page["id"], example["payload"])["result"]
            for item in page["show"]:
                catalogue.at(result, item["at"])
            if trace := page.get("trace"):
                assert catalogue.at(result, trace["at"])


def test_a_new_engine_appears_and_a_broken_one_is_reported(tmp_path, monkeypatch):
    here = tmp_path / "next"
    shutil.copytree(
        catalogue.HERE, here, ignore=shutil.ignore_patterns("__pycache__", "data", "s2")
    )
    monkeypatch.setattr(catalogue, "HERE", here)
    monkeypatch.setattr(host, "BRICKS", here / "bricks")
    shutil.copytree(here / "bricks" / "horizon", here / "bricks" / "newcomer")
    manifest = here / "bricks" / "newcomer" / "manifest.json"
    manifest.write_text(manifest.read_text().replace('"id": "horizon"', '"id": "newcomer"'))
    page = here / "bricks" / "frontier" / "lab.json"
    page.write_text(
        page.read_text(encoding="utf-8").replace("/observed_rate/mean_broken", "/nowhere"),
        encoding="utf-8",
    )
    future = here / "bricks" / "cascade" / "lab.json"
    future.write_text(
        future.read_text(encoding="utf-8").replace('"lab": 1', '"lab": 2'), encoding="utf-8"
    )
    built = catalogue.build()
    assert "newcomer" in {p["id"] for p in built["pages"]}
    assert {s["id"] for s in built["skipped"]} == {"frontier", "cascade"}


@pytest.fixture
def call():
    with serve.server(0) as s:
        Thread(target=s.serve_forever, daemon=True).start()
        port = s.server_address[1]

        def send(method, path, body=None, headers=None):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
            c.request(method, path, body, headers or {})
            r = c.getresponse()
            return r.status, json.loads(r.read())

        yield send
        s.shutdown()


def test_service_runs_an_engine_and_refuses_the_rest(call):
    assert call("GET", "/catalogue")[1]["catalogue"] == 1
    good = json.dumps({"strategy": "replay", "stale": False})
    status, out = call("POST", "/run/effects", good)
    assert status == 200 and out == host.run("effects", json.loads(good))
    assert call("POST", "/run/..%2Feffects", good)[0] == 422
    assert call("POST", "/run/effects", "[]") == (422, {"error": "object_expected"})
    assert call("POST", "/run/effects", "{")[1] == {"error": "invalid_json"}
    assert call("GET", "/etc/passwd")[0] == 404
    assert call("GET", "/catalogue", headers={"Host": "evil.example"})[0] == 403
    assert call("POST", "/run/effects", good, {"Origin": "https://evil.example"})[0] == 403
    assert call("POST", "/run/effects", b"", {"Content-Length": str(host.MAX_BYTES + 1)})[0] == 413


def test_a_named_service_answers_to_its_name_only():
    with serve.server(0, "lab") as s:
        Thread(target=s.serve_forever, daemon=True).start()
        port = s.server_address[1]
        for name, status in ((f"lab:{port}", 200), (f"evil.example:{port}", 403)):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
            c.request("GET", "/catalogue", headers={"Host": name})
            assert c.getresponse().status == status
            c.close()
        s.shutdown()
