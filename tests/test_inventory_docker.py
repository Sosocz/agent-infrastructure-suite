"""The inventory connector against real Docker objects. Skipped where Docker is absent."""

import shutil
import subprocess
from types import SimpleNamespace
from uuid import uuid4

import pytest

from integrations.executor import Sandbox
from integrations.inventory import labelled, observe
from tests.test_executor_docker import IMAGE

pytestmark = pytest.mark.skipif(
    shutil.which("docker") is None or not Sandbox().available(), reason="Docker is not running"
)


def docker(*args):
    done = subprocess.run(["docker", *args], capture_output=True, text=True, check=True)
    return done.stdout.strip()


def test_real_objects_are_listed_until_they_are_removed():
    mark, owner = "test-" + uuid4().hex[:12], "a" * 32
    labels = lambda what: [
        *("--label", f"ais.workspace={owner}"),
        *("--label", f"ais.resource={mark}/{what}"),
        *("--label", f"ais.owner={owner}", "--label", "ais.epoch=3"),
    ]
    lease = {"resource": f"{mark}/gone", "owner": owner, "epoch": 1}
    client = SimpleNamespace(
        sync_reservations=lambda _: {"reservations": [lease], "truncated": False}
    )
    seen = lambda: {
        r["resource"].removeprefix(mark + "/"): (r["exists"], r["epoch"])
        for r in observe(client, owner, prefix=mark + "/")
    }
    created = []
    try:
        created.append(("volume", docker("volume", "create", *labels("volume"), mark)))
        created.append(("network", docker("network", "create", *labels("network"), mark)))
        created.append(("container", docker("create", *labels("container"), IMAGE, "true")))
        assert seen() == {
            "container": (True, 3),
            "gone": (False, 1),
            "network": (True, 3),
            "volume": (True, 3),
        }
    finally:
        for kind, ident in reversed(created):
            docker(kind, "rm", ident)
    assert seen() == {"gone": (False, 1)}
    assert not [x for x in labelled() if x["resource"].startswith(mark)]
