"""Secure sum engine: identical protocol in the SDK, exact totals, privacy accounting, refusals."""

import inspect
import math
from fractions import Fraction
from pathlib import Path
from random import Random

import pytest
from ais_client import secure_sum as sdk
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from backend.engines import privacy
from backend.engines import secure_sum as host

ROOT = Path(__file__).resolve().parents[2]


def terms(n=5, threshold=4, colluders=1, **over):
    ids = [Ed25519PrivateKey.generate() for _ in range(n)]
    ids.sort(key=lambda k: k.public_key().public_bytes_raw().hex())
    base = {
        "protocol": host.PROTOCOL,
        "nonce": "a" * 64,
        "dataset": "d",
        "participants": [k.public_key().public_bytes_raw().hex() for k in ids],
        "threshold": threshold,
        "colluders": colluders,
        "statistics": ["x", "y"],
        "low": -10,
        "high": 1000,
        "unit": "person",
        "sensitivity_squared": 1,
        "rho_micro": 500_000,
    }
    return ids, base | over


def run(tmp_path, spec, ids, values, leave=None):
    """In-memory relay. `leave[i]` is the first step participant i does not answer."""
    leave = leave or {}
    plan = host.read_terms(spec)
    people = {
        i: sdk.Participant(
            k,
            spec,
            values[i],
            trusted=set(spec["participants"]),
            journal=sdk.Journal(tmp_path / f"j{i}", 10**8),
            sensitivity_squared=1,
        )
        for i, k in enumerate(ids, 1)
    }
    sets, sent = {}, {}
    alive = list(people)
    for step in host.STEPS:
        alive = [i for i in alive if leave.get(i) != step]
        sent[step] = {}
        for i in alive:
            inbox = {
                "keys": lambda i: {},
                "shares": lambda i: {"keys": sent["keys"]},
                "masked": lambda i: {
                    "shares": {
                        j: m["payload"]["to"][str(i)] for j, m in sent["shares"].items() if j != i
                    }
                },
                "confirm": lambda i: {"masked": sets["masked"]},
                "unmask": lambda i: {
                    "confirm": {j: m["signature"] for j, m in sent["confirm"].items()}
                },
            }[step](i)
            message = people[i].answer(step, inbox)
            host.verify(spec, plan, step, i, message["payload"], message["signature"])
            host.check_payload(spec, sets, step, i, message["payload"])
            sent[step][i] = message
        sets[step] = sorted(sent[step])
    payloads = [{i: m["payload"] for i, m in sent[s].items()} for s in ("keys", "masked", "unmask")]
    return plan, sets, host.total(spec, plan, sets, *payloads), sent


def test_the_participant_runs_the_same_protocol_and_sampler_as_the_host():
    def part(path, start, end):
        return (ROOT / path).read_text("utf-8").split(start)[1].split(end)[0]

    marks = ("# --- protocol (identical in the SDK) ---", "# --- end of protocol ---")
    engine, client = "backend/engines/secure_sum.py", "sdk/python/ais_client/secure_sum.py"
    assert part(engine, *marks) == part(client, *marks)
    for name in ("_bernoulli", "_bernoulli_exp", "_laplace", "discrete_gaussian"):
        ours = inspect.getsource(getattr(sdk, name)).split()
        assert ours == inspect.getsource(getattr(privacy, name)).split(), name


@pytest.mark.parametrize(
    "leave", [{}, {2: "masked"}, {2: "confirm"}, {2: "unmask"}, {1: "shares"}, {5: "keys"}]
)
def test_total_is_exact_without_noise_for_every_departure(tmp_path, monkeypatch, leave):
    monkeypatch.setattr(sdk, "discrete_gaussian", lambda s2: 0)
    ids, spec = terms()
    rng = Random(7)
    values = {i: {"x": rng.randint(-10, 1000), "y": -10} for i in range(1, 6)}
    plan, sets, result, _ = run(tmp_path, spec, ids, values, leave)
    counted = [i for i in values if leave.get(i) not in ("keys", "shares", "masked")]
    assert sets["masked"] == counted
    for name in ("x", "y"):
        assert result[name] == plan.scale * sum(values[i][name] for i in counted)


def test_noise_has_the_announced_variance_and_masks_hide_the_vector(tmp_path):
    ids, spec = terms(statistics=[f"s{i:04}" for i in range(4000)], low=0, high=1)
    values = {i: dict.fromkeys(spec["statistics"], 0) for i in range(1, 6)}
    plan, _, result, sent = run(tmp_path, spec, ids, values)
    want = 5 * float(plan.share_variance)
    got = sum(v * v for v in result.values()) / len(result)
    assert abs(got / want - 1) < 6 * math.sqrt(2 / 4000)
    raw = host.b64decode(sent["masked"][1]["payload"]["vector"])
    lanes = host.unpack(int.from_bytes(raw, "little"), 4000)
    # Uniform on 56 bits: the mean magnitude of centred values is 2^54.
    assert 0.95 < sum(map(abs, lanes)) / 4000 / 2**54 < 1.05


@pytest.mark.parametrize("rho", [1, 1000, 500_000, 100_000_000])
@pytest.mark.parametrize("shape", [(3, 3, 1), (5, 4, 1), (128, 100, 40)])
def test_loss_against_the_worst_coalition_stays_within_the_charge(rho, shape):
    _, spec = terms(*shape, rho_micro=rho, low=0, high=1)
    plan = host.read_terms(spec)
    assert host.loss(spec, plan, shape[1] - shape[2]) <= rho / host.MICRO
    honest = shape[1] - shape[2]
    assert plan.share_variance * honest * 2 * Fraction(rho, 10**6) >= plan.scale**2


def test_bad_terms_are_refused():
    for over in (
        {"threshold": 3},
        {"colluders": 4},
        {"low": 5, "high": 5},
        {"unit": "participant"},
        {"high": True},
        {"statistics": ["y", "x"]},
        {"extra": 1},
        {"high": 10**15, "rho_micro": 100 * host.MICRO},
    ):
        with pytest.raises(host.Refused):
            host.read_terms(terms(**over)[1])


def test_participant_refuses_strangers_replays_split_views_and_its_own_budget(tmp_path):
    ids, spec = terms()
    values = {"x": 1, "y": 1}
    keys = set(spec["participants"])

    def join(trusted=keys, budget=10**8, name="z", **kw):
        kw = {"sensitivity_squared": 1} | kw
        journal = sdk.Journal(tmp_path / name, budget)
        return sdk.Participant(ids[0], spec, values, trusted=trusted, journal=journal, **kw)

    with pytest.raises(sdk.Refused, match="unknown_participants"):
        join(trusted=set(spec["participants"][:-1]))
    with pytest.raises(sdk.Refused, match="sensitivity_not_covered"):
        join(sensitivity_squared=2)
    one = join()
    one.answer("keys", {})
    with pytest.raises(sdk.Refused, match="already"):
        one.answer("keys", {})
    # A host substituting a key without the owner's signature is caught.
    people = {
        i: sdk.Participant(
            k,
            spec,
            values,
            trusted=keys,
            journal=sdk.Journal(tmp_path / f"p{i}", 10**8 if i > 1 else 1),
            sensitivity_squared=1,
        )
        for i, k in enumerate(ids, 1)
    }
    sent = {i: p.answer("keys", {}) for i, p in people.items()}
    forged = sent | {3: sent[3] | {"payload": sent[4]["payload"]}}
    with pytest.raises(sdk.Refused, match="invalid_signature"):
        people[5].answer("shares", {"keys": forged})
    shares = {i: people[i].answer("shares", {"keys": sent}) for i in (1, 2, 3, 4)}

    def to(i):
        return {"shares": {j: m["payload"]["to"][str(i)] for j, m in shares.items() if j != i}}

    with pytest.raises(sdk.Refused, match="own_budget_exhausted"):
        people[1].answer("masked", to(1))
    for i in (2, 3, 4):
        people[i].answer("masked", to(i))
    seen = {i: people[i].answer("confirm", {"masked": [1, 2, 3, 4]}) for i in (2, 3)}
    # The host shows participant 4 another view than the one the others signed.
    seen[4] = people[4].answer("confirm", {"masked": [1, 2, 3, 4]})
    lie = {i: m["signature"] for i, m in seen.items()} | {1: "0" * 128}
    with pytest.raises(sdk.Refused, match="invalid_signature"):
        people[4].answer("unmask", {"confirm": lie})
    with pytest.raises(sdk.Refused, match="group_too_small"):
        people[3].answer("unmask", {"confirm": {i: m["signature"] for i, m in seen.items()}})
