"""Observe which Docker resources of this machine really exist, and compare them with the leases of AIS.

A resource takes part when it carries four labels, copied from the receipt of its Sync reservation:

    ais.workspace=<id>   ais.resource=docker/build-7   ais.owner=<key id>   ais.epoch=<epoch>

``observe`` lists the labelled containers, volumes and networks, running or not, and adds as absent every live
reservation under the prefix for which nothing was found. A manager key records the inventory, and AIS answers
for each resource: ``retained`` (its lease is live), ``orphan_candidate`` (it exists and its lease has ended),
``absent`` or ``unknown``.

Read only: this module never stops, removes or releases anything. A label is a declaration by whoever created
the resource; what is observed here is that the resource exists on this Docker, at this moment.
"""

import json
import re
import subprocess
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from ais_client import Client

LISTINGS = {
    "container": ("container", "ls", "--all"),
    "volume": ("volume", "ls"),
    "network": ("network", "ls"),
}
RESOURCE = re.compile(r"^[a-zA-Z0-9._:/-]{1,128}$")
IDENT = re.compile(r"^[a-f0-9]{32}$")
EPOCH = re.compile(r"^[1-9][0-9]{0,15}$")
FORMATS = {"workspace": IDENT, "resource": RESOURCE, "owner": IDENT, "epoch": EPOCH}
LIMIT = 512


class Unreadable(Exception):
    """No complete inventory could be made, so none is given."""


def _docker(runner: Callable[..., Any], *args: str) -> str | None:
    """What Docker prints, or None when it answers with an error."""
    try:
        done = runner(["docker", *args], capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Unreadable("docker_unavailable") from error
    return None if done.returncode else done.stdout.decode("utf-8", "replace")


def _list(runner: Callable[..., Any], kind: str) -> list[str]:
    ids = _docker(runner, *LISTINGS[kind], "--quiet", "--filter", "label=ais.resource")
    if ids is None:
        raise Unreadable("docker_unavailable")
    return ids.split()


def labelled(runner: Callable[..., Any] = subprocess.run) -> list[dict[str, Any]]:
    """Every labelled object: {"kind", "id", "workspace", "resource", "owner", "epoch"}."""
    found = []
    for kind in LISTINGS:
        for ident in _list(runner, kind):
            path = ".Config.Labels" if kind == "container" else ".Labels"
            raw = _docker(runner, kind, "inspect", "--format", "{{json " + path + "}}", ident)
            if raw is None:
                if ident in _list(runner, kind):
                    raise Unreadable(f"{kind} {ident[:12]} cannot be inspected")
                continue  # removed since it was listed
            labels = json.loads(raw) or {}
            values = {name: labels.get("ais." + name, "") for name in FORMATS}
            if not all(FORMATS[name].fullmatch(value) for name, value in values.items()):
                raise Unreadable(f"invalid labels on {kind} {ident[:12]}")
            found.append({"kind": kind, "id": ident} | values | {"epoch": int(values["epoch"])})
    return found


def observe(
    client: Client,
    workspace: str,
    *,
    prefix: str = "docker/",
    runner: Callable[..., Any] = subprocess.run,
) -> list[dict[str, Any]]:
    """The observations of one workspace, ready for ``Client.submit_resource_inventory``."""
    # Leases first: a resource created while Docker is being listed is then seen, never reported absent.
    listing = client.sync_reservations(workspace)
    if listing["truncated"]:
        raise Unreadable("too many live reservations to list them all")
    leases = {r["resource"]: r for r in listing["reservations"] if r["resource"].startswith(prefix)}
    at = datetime.now(UTC).isoformat()
    seen: dict[str, tuple[str, int]] = {}
    for item in labelled(runner):
        if item["workspace"] != workspace or not item["resource"].startswith(prefix):
            continue
        # Several objects of one resource: the oldest epoch speaks, since it is the one left behind.
        claim = (item["owner"], item["epoch"])
        if item["resource"] not in seen or claim[1] < seen[item["resource"]][1]:
            seen[item["resource"]] = claim
    rows = [
        {"resource": name, "owner": owner, "epoch": epoch, "observed_at": at, "exists": True}
        for name, (owner, epoch) in seen.items()
    ]
    rows += [
        {
            "resource": name,
            "owner": lease["owner"],
            "epoch": lease["epoch"],
            "observed_at": at,
            "exists": False,
        }
        for name, lease in leases.items()
        if name not in seen
    ]
    if len(rows) > LIMIT:
        raise Unreadable(f"more than {LIMIT} resources: use a narrower prefix")
    return sorted(rows, key=lambda row: row["resource"])


def compare(
    client: Client,
    workspace: str,
    *,
    prefix: str = "docker/",
    max_age_seconds: int = 300,
    runner: Callable[..., Any] = subprocess.run,
) -> dict[str, Any]:
    """Record the inventory with a manager key, then read what AIS concludes from it."""
    observations = observe(client, workspace, prefix=prefix, runner=runner)
    if not observations:
        return {"inventory": None, "resources": {}, "can_delete": False}
    record = client.submit_resource_inventory(
        {"workspace": workspace, "observations": observations}
    )
    return client.inspect_resource_inventory(
        {"workspace": workspace, "inventory": record["id"], "max_age_seconds": max_age_seconds}
    )
