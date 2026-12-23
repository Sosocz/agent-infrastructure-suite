from copy import deepcopy
from uuid import uuid4

import pytest
from ais_client import Client

from integrations.transfer.capture import capture, fingerprint
from integrations.transfer.evidence import Packet, policy_digest
from tests.api.test_capture import BASE
from tests.api.test_sdk_products import URL, transport  # noqa: F401


@pytest.fixture
def job(transport, tmp_path):  # noqa: F811
    from backend.core import issue
    from integrations.transfer.resume import resume, run_index

    for name in ("rule.txt", "calc.py", "tool.txt", "left.txt", "right.txt"):
        (tmp_path / name).write_text(name + " sample")
    tasks = {
        k: dict(
            BASE,
            artifact=k + ".index.json",
            inputs=([k + ".txt"] if k != "both" else []),
            parents=(["left"] if k == "both" else []),
        )
        for k in ("left", "right", "both")
    }
    plan = {"goal": "review", "tasks": tasks}
    trace = run_index(tmp_path, deepcopy(tasks))
    goals = {k: {"weight": 1, "alternatives": [[k]]} for k in tasks}
    _, key = issue(uuid4().hex, "manager", ["transfers"])
    with Client(URL, key, transport=transport) as client:
        row = client.transfers.export(capture(tmp_path, plan).manifest)
        grant = {
            "transfer": row["id"],
            "revision": row["manifest_sha256"],
            "policy": policy_digest(goals, []),
            "trace": fingerprint(trace),
            "allowed": set(tasks),
        }
        initial = deepcopy(plan)

        def execute(fn, authority=lambda: grant):
            if plan != initial:
                # The producer exported a different declaration than the runner observed.
                altered = client.transfers.export(capture(tmp_path, plan).manifest)
                grant.update(transfer=altered["id"], revision=altered["manifest_sha256"])
            return resume(client, tmp_path, plan, trace, authority, goals, [], 8192, fn)

        yield execute, grant, plan, trace


def test_only_consumed_bytes_reach_executor(job, monkeypatch, tmp_path):
    execute, grant, _, _ = job
    original = Packet.consume
    calls = []

    def record(self, *a, **kw):
        self.lines = b"not context"
        checked = original(self, *a, **kw)
        calls.append(checked)
        return checked

    monkeypatch.setattr(Packet, "consume", record)
    out = execute(dict)
    assert calls == [out] and set(out) == grant["allowed"]
    (tmp_path / "left.index.json").write_text("replaced")
    assert out["left"] != b"replaced"
    assert set(execute(dict)) == {"right"}


@pytest.mark.parametrize(
    "reason", ["unobserved", "hidden", "extra_input", "external", "changed", "unknown"]
)
def test_independent_branch(job, tmp_path, reason):
    execute, grant, plan, trace = job
    task = plan["tasks"]["both"]
    if reason == "hidden":
        task["parents"] = []
    elif reason == "extra_input":
        task["inputs"] = ["right.txt"]
    elif reason == "unobserved":
        del trace["both"]
        grant["trace"] = fingerprint(trace)
    elif reason == "external":
        task["external"] = True
    elif reason == "unknown":
        trace["both"]["complete"] = False
        grant["trace"] = fingerprint(trace)
    else:
        (tmp_path / "left.txt").write_text("new input")
    result = execute(dict)
    assert set(result) == ({"right"} if reason == "changed" else {"left", "right"})


@pytest.mark.parametrize("field", ["revision", "policy", "allowed", "trace"])
def test_revoked_at_handoff(job, field):
    execute, grant, _, _ = job
    states = iter([grant, grant, grant | {field: set() if field == "allowed" else "0" * 64}])
    with pytest.raises(ValueError):
        execute(lambda _: pytest.fail("consumer reached"), lambda: next(states))


def test_unsupported_archive_and_missing_pin(job, tmp_path):
    execute, grant, plan, _ = job
    grant.pop("trace")
    with pytest.raises(ValueError):
        execute(dict)
    from integrations.transfer.resume import run_index

    (tmp_path / "inputs.zip").write_bytes(b"PK\x03\x04")
    with pytest.raises(ValueError):
        run_index(
            tmp_path,
            {"z": plan["tasks"]["left"] | {"inputs": ["inputs.zip"], "artifact": "z.index.json"}},
        )


def test_undeclared_file_is_not_opened(job, monkeypatch):
    execute, _, plan, _ = job
    plan["tasks"]["both"]["inputs"] = ["right.txt"]
    from integrations.transfer import capture as module

    real = module.read_file
    reads = []

    def record(*args):
        reads.append(args[1])
        return real(*args)

    monkeypatch.setattr(module, "read_file", record)
    assert set(execute(dict)) == {"left", "right"}
    # One producer capture for the inaccurate manifest. No consumer read for 'both'.
    assert reads.count("both.index.json") == 1
