"""The Docker inventory connector: what exists on the machine against the live leases of a workspace."""

import json
import subprocess
from uuid import uuid4

import pytest
from ais_client import Client
from sqlalchemy import text

from integrations.inventory import Unreadable, compare, observe
from tests.api.test_sdk_products import URL, transport  # noqa: F401


class Docker:
    """Answers `ls --quiet` and `inspect` for a fixed set of labelled objects."""

    def __init__(self, **objects):
        self.objects, self.calls = objects, []

    def __call__(self, argv, **_):
        self.calls.append(argv)
        _, kind, verb, *rest = argv
        if verb == "ls":
            out = "\n".join(i for i, (k, _) in self.objects.items() if k == kind)
        else:
            out = json.dumps(self.objects[rest[-1]][1])
        return subprocess.CompletedProcess(argv, 0, out.encode(), b"")


@pytest.fixture
def team(transport):  # noqa: F811
    from backend.core import issue

    org = uuid4().hex
    _, lead_key = issue(org, "manager", ("sync",))
    agent, agent_key = issue(org, "agent", ("sync",))
    with (
        Client(URL, lead_key, transport=transport) as boss,
        Client(URL, agent_key, transport=transport) as worker,
    ):
        ws = boss.sync("create_workspace", request_id="w", members=[agent])["workspace"]

        def reserve(name):
            held = worker.sync("reserve", request_id=uuid4().hex, workspace=ws, resources=[name])
            return {
                "ais.workspace": ws,
                "ais.resource": name,
                "ais.owner": agent,
                "ais.epoch": str(held["held"][0]["epoch"]),
            }

        yield {"org": org, "ws": ws, "boss": boss, "worker": worker, "reserve": reserve}


def test_retained_orphaned_and_absent(team, db):
    live, old, gone = (team["reserve"]("docker/" + n) for n in ("live", "old", "gone"))
    team["reserve"]("src/app.py")  # not a Docker resource: outside the prefix, never reported
    docker = Docker(c1=("container", live), v1=("volume", old))
    assert gone["ais.resource"] == "docker/gone"
    report = compare(team["boss"], team["ws"], runner=docker)
    assert report["resources"] == {
        "docker/gone": "absent",
        "docker/live": "retained",
        "docker/old": "retained",
    }
    with db.begin() as conn:  # the lease of `old` ends, its volume stays
        conn.execute(text("SELECT set_config('suite.org', :org, true)"), {"org": team["org"]})
        conn.execute(
            text(
                "UPDATE resources SET body=jsonb_set(body,'{expires_at}',"
                "to_jsonb((now()-interval '1 second')::text)) WHERE org=:org "
                "AND kind='sync_reservation' AND body->>'resource'='docker/old'"
            ),
            {"org": team["org"]},
        )
    report = compare(team["boss"], team["ws"], runner=docker)
    assert report["resources"]["docker/old"] == "orphan_candidate"
    assert report["resources"]["docker/live"] == "retained" and report["can_delete"] is False
    assert {c[2] for c in docker.calls} == {"ls", "inspect"}  # reading, and nothing else


def test_a_renewed_lease_still_covers_what_was_created_under_it(team):
    """Docker labels never change, while each renewal raises the epoch."""
    labels = team["reserve"]("docker/build")
    renew = {"workspace": team["ws"], "resources": ["docker/build"]}
    for epoch in (1, 2):
        team["worker"].sync(
            "reserve", request_id=f"r{epoch}", epochs={"docker/build": epoch}, **renew
        )
    docker = Docker(a=("container", labels))
    ask = lambda: compare(team["boss"], team["ws"], runner=docker)["resources"]["docker/build"]
    assert ask() == "retained"
    team["worker"].sync("release", request_id="end", epochs={"docker/build": 3}, **renew)
    assert ask() == "orphan_candidate"
    # Taken again: the old container is not covered by the new lease, and AIS does not guess whose it is.
    team["reserve"]("docker/build")
    assert ask() == "unknown"


def test_two_objects_of_one_resource_are_judged_by_the_older(team):
    labels = team["reserve"]("docker/build")
    docker = Docker(
        a=("container", labels | {"ais.epoch": "2"}), b=("container", labels | {"ais.epoch": "1"})
    )
    [row] = observe(team["boss"], team["ws"], runner=docker)
    assert row["epoch"] == 1


def test_another_workspace_on_the_same_docker_is_left_alone(team):
    labels = team["reserve"]("docker/build")
    docker = Docker(a=("container", labels | {"ais.workspace": "f" * 32}))
    assert compare(team["boss"], team["ws"], runner=docker)["resources"] == {
        "docker/build": "absent"
    }


def test_an_object_removed_meanwhile_is_skipped(team):
    docker = Docker(a=("container", team["reserve"]("docker/build")))

    def vanishing(argv, **options):
        if argv[2] == "inspect":
            docker.objects.clear()
            return subprocess.CompletedProcess(argv, 1, b"", b"")
        return docker(argv, **options)

    [row] = observe(team["boss"], team["ws"], runner=vanishing)
    assert row["exists"] is False


def test_the_command_says_when_it_has_no_inventory(monkeypatch, capsys):
    from integrations.inventory.__main__ import main

    monkeypatch.delenv("AIS_URL", raising=False)
    assert main(["w"]) == 2
    monkeypatch.setenv("AIS_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("AIS_MANAGER_KEY", "ais_" + "x" * 32)
    assert main(["a" * 32]) == 2
    assert "cannot be reached" in capsys.readouterr().out
    monkeypatch.setenv("AIS_URL", "http://127.0.0.1:abc")
    monkeypatch.setenv("AIS_MANAGER_KEY", "ais_" + "x" * 32)
    assert main(["a" * 32]) == 2


def test_no_partial_inventory(team):
    bad = Docker(c1=("container", {"ais.resource": "docker/x", "ais.owner": "a" * 32}))
    with pytest.raises(Unreadable, match="invalid labels"):
        observe(team["boss"], team["ws"], runner=bad)
    down = lambda argv, **_: subprocess.CompletedProcess(argv, 1, b"", b"")
    with pytest.raises(Unreadable, match="docker_unavailable"):
        observe(team["boss"], team["ws"], runner=down)
    assert compare(team["boss"], team["ws"], runner=Docker())["resources"] == {}
