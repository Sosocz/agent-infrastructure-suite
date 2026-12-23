"""Take part in a sum without showing one's own values to the host or to the other parties.

This code composes published protocols and has had NO external cryptographic review. The
protocol, its threat model and what it does not cover are described in
`backend/engines/secure_sum.py`. The section below is kept identical to that file, and a test
compares the two: a participant derives everything from the terms, not from what the host says.

Secrets of a round live in memory only. A participant that restarts counts as absent, and the
others finish without it.
"""

import json
import re
import struct
from base64 import b64decode, b64encode
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
from math import ceil, exp, isqrt, pi
from os import PathLike
from pathlib import Path
from secrets import randbelow, token_bytes
from time import monotonic, sleep
from typing import Any

import httpx
from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
)
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from ais_client import APIError, Client, _identifier
from ais_client._keys import signing_key

from ._checkpoint import atomic_save, locked

# --- protocol (identical in the SDK) ---
Data = dict[str, Any]
CONTEXT = b"AIS-SECURE-SUM-V1\x00"
PROTOCOL = "ais-secure-sum-v1"
STEPS = ("keys", "shares", "masked", "confirm", "unmask")
MAX_PARTICIPANTS, MAX_STATISTICS = 128, 10_000
MAX_INT, MAX_VALUE = 2**53 - 1, 10**15
MICRO = 1_000_000
# Vectors are added modulo 2^56. Each element sits in 8 bytes of one large integer, so adding
# two vectors is one integer addition: the spare byte absorbs carries.
BITS, LANE = 56, 8
# Smallest prime above 2^256: any 32-byte secret is a field element.
PRIME = 2**256 + 297
SHARE = 33
# Below this variance, a sum of discrete Gaussians is not close enough to a discrete Gaussian.
MIN_SHARE_VARIANCE = 4
HEX = re.compile(r"[0-9a-f]{64}\Z")
SIGNATURE = re.compile(r"[0-9a-f]{128}\Z")
NAME = re.compile(r"[a-zA-Z0-9._:/-]{1,128}\Z")
FIELDS = {
    "protocol",
    "nonce",
    "dataset",
    "participants",
    "threshold",
    "colluders",
    "statistics",
    "low",
    "high",
    "unit",
    "sensitivity_squared",
    "rho_micro",
}


class Refused(ValueError):
    """The message, the terms or the view of the round cannot be accepted. Nothing was sent."""


@dataclass(frozen=True)
class Plan:
    """What the terms imply. Everyone derives it alone from the same document."""

    round: bytes
    # Values are multiplied by `scale` before the noise, and the published sum divided by it.
    scale: int
    share_variance: Fraction
    # |scaled sum| stays below this, except with probability under 2^-160.
    bound: int


def canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _integer(value, low, high):
    return type(value) is int and low <= value <= high


def _is(pattern, value):
    return type(value) is str and pattern.match(value) is not None


def _names(values, pattern, low, high):
    return (
        type(values) is list
        and low <= len(values) <= high
        and all(_is(pattern, v) for v in values)
        and values == sorted(set(values))
    )


def read_terms(terms: Any) -> Plan:
    if type(terms) is not dict or terms.keys() != FIELDS:
        raise Refused("invalid_terms")
    n = len(terms["participants"]) if type(terms["participants"]) is list else 0
    low, high = terms["low"], terms["high"]
    if not (
        terms["protocol"] == PROTOCOL
        and _is(HEX, terms["nonce"])
        and _is(NAME, terms["dataset"])
        and _is(NAME, terms["unit"])
        and _names(terms["participants"], HEX, 3, MAX_PARTICIPANTS)
        and _names(terms["statistics"], NAME, 1, MAX_STATISTICS)
        and _integer(low, -MAX_VALUE, MAX_VALUE)
        and _integer(high, low + 1, MAX_VALUE)
        and _integer(terms["colluders"], 0, n - 2)
        and _integer(terms["threshold"], 2, n)
        and _integer(terms["sensitivity_squared"], 1, MAX_INT)
        and _integer(terms["rho_micro"], 1, 100 * MICRO)
    ):
        raise Refused("invalid_terms")
    try:
        for key in terms["participants"]:
            signing_key(key)
    except ValueError as exc:
        raise Refused("weak_participant_key") from exc
    if 2 * terms["threshold"] <= n + terms["colluders"]:
        raise Refused("threshold_too_low")
    if terms["unit"] == "participant" and terms["sensitivity_squared"] < whole_range(terms):
        raise Refused("sensitivity_below_the_range")
    honest = terms["threshold"] - terms["colluders"]
    # The extra 2^-20 of variance pays for the distance between the sum of shares and an exact
    # discrete Gaussian (see `loss`).
    variance = Fraction(
        terms["sensitivity_squared"] * MICRO * (2**20 + 1), 2 * terms["rho_micro"] * honest * 2**20
    )
    scale = max(1, isqrt(ceil(MIN_SHARE_VARIANCE / variance) - 1) + 1)
    share = variance * scale**2
    bound = n * scale * max(abs(low), abs(high)) + 16 * (isqrt(ceil(n * share)) + 1)
    if bound >= 2 ** (BITS - 1):
        raise Refused("range_too_large")
    digest = sha256(CONTEXT + b"terms\x00" + canonical(terms)).digest()
    return Plan(digest, scale, share, bound)


def whole_range(terms: Data) -> int:
    """Squared distance between the two most different vectors one participant can submit."""
    return len(terms["statistics"]) * (terms["high"] - terms["low"]) ** 2


def loss(terms: Data, plan: Plan, honest: int) -> float:
    """zCDP loss against someone who knows all but `honest` of the noise shares in the sum.

    Kairouz, Liu and Steinke, "The Distributed Discrete Gaussian Mechanism", ICML 2021,
    proposition 14, first bound: D_a <= a D^2 / (2 h s2) + tau d.
    """
    s2 = float(plan.share_variance)
    tau = 10 * sum(exp(-2 * pi**2 * s2 * k / (k + 1)) for k in range(1, honest))
    exact = terms["sensitivity_squared"] * plan.scale**2 / (2 * honest * s2)
    return exact + tau * len(terms["statistics"])


def signed(plan: Plan, step: str, sender: int, payload: Data) -> bytes:
    return CONTEXT + b"message\x00" + canonical([plan.round.hex(), step, sender, payload])


def verify(terms: Data, plan: Plan, step: str, sender: int, payload: Data, signature: Any) -> None:
    if not _is(SIGNATURE, signature):
        raise Refused("invalid_signature")
    key = signing_key(terms["participants"][sender - 1])
    try:
        key.verify(bytes.fromhex(signature), signed(plan, step, sender, payload))
    except InvalidSignature as exc:
        raise Refused("invalid_signature") from exc


def agree(secret: X25519PrivateKey, public: str, use: bytes, plan: Plan, a: int, b: int) -> bytes:
    """Key for one use, one round and one ordered pair."""
    shared = secret.exchange(X25519PublicKey.from_public_bytes(bytes.fromhex(public)))
    info = CONTEXT + use + plan.round + bytes([a, b])
    return HKDF(hashes.SHA256(), 32, None, info).derive(shared)


def pair_seed(secret: X25519PrivateKey, public: str, plan: Plan, a: int, b: int) -> bytes:
    return agree(secret, public, b"mask", plan, min(a, b), max(a, b))


def _lanes(element: int, size: int) -> int:
    return int.from_bytes(element.to_bytes(LANE, "little") * size, "little")


def pack(values: list[int]) -> int:
    lanes = struct.pack(f"<{len(values)}Q", *(v % 2**BITS for v in values))
    return int.from_bytes(lanes, "little")


def unpack(vector: int, size: int) -> list[int]:
    """Elements as signed integers around zero."""
    values = struct.unpack(f"<{size}Q", vector.to_bytes(LANE * size, "little"))
    return [v - 2**BITS if v >= 2 ** (BITS - 1) else v for v in values]


def add(a: int, b: int, size: int) -> int:
    return (a + b) & _lanes(2**BITS - 1, size)


def subtract(a: int, b: int, size: int) -> int:
    return (a + _lanes(2**BITS, size) - b) & _lanes(2**BITS - 1, size)


def mask(seed: bytes, size: int) -> int:
    """Uniform vector: ChaCha20 keystream of a seed used once."""
    stream = Cipher(algorithms.ChaCha20(seed, bytes(16)), None).encryptor()
    return int.from_bytes(stream.update(bytes(LANE * size)), "little") & _lanes(2**BITS - 1, size)


# --- end of protocol ---


# --- sampler (identical to backend/engines/privacy.py) ---
def _bernoulli(p: Fraction):
    return randbelow(p.denominator) < p.numerator


def _bernoulli_exp(x: Fraction):
    """True with probability exp(-x), for x >= 0."""
    while x > 1:
        if not _bernoulli_exp(Fraction(1)):
            return False
        x -= 1
    k = 1
    while _bernoulli(x / k):
        k += 1
    return k % 2 == 1


def _laplace(scale: int):
    """Discrete Laplace: P(y) proportional to exp(-|y| / scale)."""
    while True:
        u = randbelow(scale)
        if not _bernoulli_exp(Fraction(u, scale)):
            continue
        v = 0
        while _bernoulli_exp(Fraction(1)):
            v += 1
        magnitude = u + scale * v
        negative = randbelow(2)
        if negative and magnitude == 0:
            continue
        return -magnitude if negative else magnitude


def discrete_gaussian(s2: Fraction):
    """P(y) proportional to exp(-y^2 / (2 s2)) on the integers."""
    scale = isqrt(s2.numerator // s2.denominator) + 1
    while True:
        y = _laplace(scale)
        if _bernoulli_exp((abs(y) - s2 / scale) ** 2 / (2 * s2)):
            return y


# --- end of sampler ---


def split(secret: int, threshold: int, points: list[int], prime: int = PRIME) -> list[int]:
    """Shamir shares: values at `points` of a random polynomial whose value at zero is secret."""
    coefficients = [randbelow(prime) for _ in range(threshold - 1)]
    shares = []
    for x in points:
        value = 0
        for a in reversed(coefficients):
            value = (value + a) * x % prime
        shares.append((value + secret) % prime)
    return shares


class Journal:
    """Losses this participant accepted, kept on its own disk: the host's ledger is not trusted."""

    def __init__(self, path: str | PathLike, budget_rho_micro: int):
        self.path, self.budget = Path(path), budget_rho_micro

    def spent(self) -> dict[str, int]:
        return json.loads(self.path.read_text("utf-8")) if self.path.exists() else {}

    def charge(self, round_id: str, rho_micro: int) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with locked(self.path):
            spent = self.spent()
            if round_id in spent:
                raise Refused("round_already_joined")
            if sum(spent.values()) + rho_micro > self.budget:
                raise Refused("own_budget_exhausted")
            atomic_save(self.path, spent | {round_id: rho_micro})


class Participant:
    """One party in one round. Each step is answered once, so a second view is never signed.

    `trusted` holds the public keys known to belong to independent parties, obtained outside the
    host. `sensitivity_squared` states how far one unit of this party's data can move its vector;
    it is computed when the protected unit is the participant itself. `min_colluders` refuses terms
    that assume fewer colluding parties than this participant fears.
    """

    def __init__(
        self,
        identity: Ed25519PrivateKey,
        terms: Data,
        values: dict[str, int],
        *,
        trusted: set[str],
        journal: Journal,
        sensitivity_squared: int | None = None,
        min_colluders: int = 0,
    ):
        self.terms, self.plan, self.journal = terms, read_terms(terms), journal
        own = identity.public_key().public_bytes_raw().hex()
        if own not in terms["participants"]:
            raise Refused("not_a_participant")
        if terms["colluders"] < min_colluders:
            raise Refused("too_few_colluders_assumed")
        if set(terms["participants"]) - {own} - set(trusted):
            raise Refused("unknown_participants")
        if values.keys() != set(terms["statistics"]):
            raise Refused("statistics_do_not_match")
        self._values = [values[name] for name in terms["statistics"]]
        if not all(_integer(v, terms["low"], terms["high"]) for v in self._values):
            raise Refused("value_out_of_range")
        if sensitivity_squared is None and terms["unit"] == "participant":
            sensitivity_squared = whole_range(terms)
        if sensitivity_squared is None or sensitivity_squared > terms["sensitivity_squared"]:
            raise Refused("sensitivity_not_covered")
        self.index = terms["participants"].index(own) + 1
        self._identity, self._next = identity, 0
        self._c, self._s = X25519PrivateKey.generate(), X25519PrivateKey.generate()
        self._b = token_bytes(32)

    def answer(self, step: str, inbox: Data) -> Data:
        """Check what the host relays for this step and build the signed reply."""
        if self._next >= len(STEPS) or step != STEPS[self._next]:
            raise Refused("step_already_answered_or_skipped")
        # Consumed even if the checks fail: a refused view is not asked again with another one.
        self._next += 1
        try:
            payload = getattr(self, "_" + step)(inbox)
        except (KeyError, TypeError, AttributeError, IndexError, InvalidTag) as exc:
            raise Refused("invalid_view") from exc
        except Refused:
            raise
        except ValueError as exc:
            raise Refused("invalid_view") from exc
        signature = self._identity.sign(signed(self.plan, step, self.index, payload)).hex()
        return {"step": step, "sender": self.index, "payload": payload, "signature": signature}

    def _group(self, members, within, step):
        members = sorted(int(i) for i in members)
        if (
            len(members) < self.terms["threshold"]
            or self.index not in members
            or not set(members) <= set(within)
        ):
            raise Refused("group_too_small_or_inconsistent:" + step)
        return members

    def _keys(self, inbox):
        self._public = {
            "c": self._c.public_key().public_bytes_raw().hex(),
            "s": self._s.public_key().public_bytes_raw().hex(),
        }
        return self._public

    def _shares(self, inbox):
        messages = {int(i): m for i, m in inbox["keys"].items()}
        everyone = range(1, len(self.terms["participants"]) + 1)
        self._u1 = self._group(messages, everyone, "keys")
        for i, message in messages.items():
            verify(self.terms, self.plan, "keys", i, message["payload"], message["signature"])
        self._peers = {i: m["payload"] for i, m in messages.items()}
        keys = [k for p in self._peers.values() for k in (p["c"], p["s"])]
        if self._peers[self.index] != self._public or len(set(keys)) != len(keys):
            raise Refused("invalid_view")
        t = self.terms["threshold"]
        s = split(int.from_bytes(self._s.private_bytes_raw(), "big"), t, self._u1)
        b = split(int.from_bytes(self._b, "big"), t, self._u1)
        self._held, to = {}, {}
        for i, s_share, b_share in zip(self._u1, s, b, strict=True):
            if i == self.index:
                self._held[i] = (s_share, b_share)
                continue
            key = agree(self._c, self._peers[i]["c"], b"share", self.plan, self.index, i)
            text = s_share.to_bytes(SHARE, "big") + b_share.to_bytes(SHARE, "big")
            # A key encrypts one message only, so the nonce can be constant.
            to[str(i)] = b64encode(ChaCha20Poly1305(key).encrypt(bytes(12), text, None)).decode()
        return {"to": to}

    def _masked(self, inbox):
        received = {int(i): v for i, v in inbox["shares"].items()}
        self._u2 = self._group({*received, self.index}, self._u1, "shares")
        for i in self._u2:
            if i == self.index:
                continue
            key = agree(self._c, self._peers[i]["c"], b"share", self.plan, i, self.index)
            text = ChaCha20Poly1305(key).decrypt(bytes(12), b64decode(received[i]), None)
            self._held[i] = tuple(int.from_bytes(text[k : k + SHARE], "big") for k in (0, SHARE))
            if max(self._held[i]) >= PRIME:
                raise Refused("invalid_view")
        size, plan = len(self._values), self.plan
        # Everything that can fail on a peer's message comes before the loss is recorded.
        seeds = {
            i: pair_seed(self._s, self._peers[i]["s"], plan, i, self.index)
            for i in self._u2
            if i != self.index
        }
        self.journal.charge(plan.round.hex(), self.terms["rho_micro"])
        vector = pack(
            [v * plan.scale + discrete_gaussian(plan.share_variance) for v in self._values]
        )
        vector = add(vector, mask(self._b, size), size)
        for i, seed in seeds.items():
            combine = add if self.index > i else subtract
            vector = combine(vector, mask(seed, size), size)
        return {"vector": b64encode(vector.to_bytes(LANE * size, "little")).decode()}

    def _confirm(self, inbox):
        self._u3 = self._group(inbox["masked"], self._u2, "masked")
        return {"shared": self._u2, "masked": self._u3}

    def _unmask(self, inbox):
        signatures = {int(i): s for i, s in inbox["confirm"].items()}
        view = {"shared": self._u2, "masked": self._u3}
        for i in self._group(signatures, self._u3, "confirm"):
            verify(self.terms, self.plan, "confirm", i, view, signatures[i])
        # For each party one of its two secrets, never both: that is what hides a late vector.
        lost = set(self._u2) - set(self._u3)
        return {
            "s": {str(i): f"{self._held[i][0]:066x}" for i in lost},
            "b": {str(i): f"{self._held[i][1]:066x}" for i in self._u3},
        }


class SecureSum:
    """Rounds of one dataset on one host."""

    def __init__(self, client: Client, dataset: str):
        self._client, self._path = client, f"datasets/{_identifier(dataset)}/secure-sums"

    def open(self, spec: Data) -> Data:
        """Manager only. Propose terms; their loss is reserved in the ledger of the dataset."""
        return self._client._call("POST", self._path, spec)

    def read(self, id: str) -> Data:
        return self._client._call("GET", f"{self._path}/{_identifier(id)}")

    def close_step(self, id: str, step: str) -> Data:
        """Manager only. Go on with those who answered, or end the round if they are too few."""
        return self._client._call("POST", f"{self._path}/{_identifier(id)}/close", {"step": step})

    def inbox(self, id: str, sender: int) -> Data:
        return self._client._call("GET", f"{self._path}/{_identifier(id)}/inbox", sender=sender)

    def send(self, id: str, message: Data) -> Data:
        return self._client._call("POST", f"{self._path}/{_identifier(id)}/messages", message)

    def take_part(
        self, id: str, participant: Participant, *, poll: float = 1.0, timeout: float = 600.0
    ) -> Data:
        """Answer every step as it opens, then return the round with its published total."""
        deadline, message = monotonic() + timeout, None
        while True:
            try:
                if message is not None:
                    self.send(id, message)
                    message = None
                view = self.inbox(id, participant.index)
                if view["status"] != "open":
                    return self.read(id)
                if view["inbox"] is not None:
                    message = participant.answer(view["step"], view["inbox"])
                    continue
            except httpx.TransportError:
                pass  # The same signed message is sent again: the host accepts it once.
            except APIError as error:
                if error.status < 500 and error.status != 429:
                    raise
            if monotonic() > deadline:
                raise TimeoutError("round_not_finished")
            sleep(poll)
