"""Sum of integer vectors held by several parties, where the host sees only the noisy total.

This code composes published protocols and has had NO external cryptographic review.

Parts, unchanged in their logic:
- Secure aggregation of Bonawitz et al., "Practical Secure Aggregation for Privacy-Preserving
  Machine Learning", CCS 2017, figure 4 with its active-adversary steps. Each participant hides
  its vector with one mask shared with every other participant, which cancels in the sum, and
  one mask of its own. Shamir shares let the others remove what a missing participant left.
- Distributed discrete Gaussian of Kairouz, Liu and Steinke, ICML 2021: noise is added in
  shares before masking, so the total is private towards the host too.
- X25519, HKDF-SHA256, ChaCha20-Poly1305, ChaCha20 and Ed25519 from `cryptography`.

Threat model, with n participants, threshold t, and c assumed colluders:
- A host that follows the protocol and any c < t participants learn the sum of the others and
  nothing else (theorem 6.3). With 2t > n + c the same holds when the host lies about who is
  present, replays or alters messages, and the sum covers at least t - c honest vectors
  (theorem 6.5). Terms that do not satisfy 2t > n + c are refused.
- That sum carries at least t - c honest noise shares, each of variance s2 = D^2 / (2 rho (t-c)):
  the loss is at most rho in zCDP (proposition 14), towards the host and c colluders together.
  Security of the masks is computational, so this is computational differential privacy.
- With m >= t vectors in the sum and k colluders, the loss is about rho (t - c) / (m - k): more
  arrivals mean less loss and more noise. With fewer than t vectors nothing is published.
- Participants must know each other's public key beforehand: a host could otherwise enrol keys
  of its own. The SDK refuses unknown keys.

Differences from figure 4: every message is signed, not only the first and the fourth; the
fourth also names who shared keys; ciphertexts are checked before the input is sent, not after.

Not covered: wrong inputs or wrong shares sent by a participant (the total may be false or the
round may fail, see Prio3 for verified inputs), a host that publishes a false total or stops the
round, more than c colluders, traffic and timing, and records opened later by a quantum computer.
"""

import json
import re
import struct
from base64 import b64decode
from binascii import Error as Base64Error
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
from math import ceil, exp, isqrt, pi
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from backend.engines.keys import signing_key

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


def _bytes(value, length):
    try:
        data = b64decode(value, validate=True) if type(value) is str else b""
    except Base64Error:
        data = b""
    if len(data) != length:
        raise Refused("invalid_payload")
    return data


def _by_index(value, members, valid):
    return (
        type(value) is dict
        and value.keys() == {str(i) for i in members}
        and all(valid(v) for v in value.values())
    )


def _share(value):
    return type(value) is str and re.fullmatch(r"[0-9a-f]{66}", value) and int(value, 16) < PRIME


def check_payload(terms: Data, sets: Data, step: str, sender: int, payload: Data) -> None:
    """Shape of a message, given who answered the previous steps."""
    if step == "keys":
        valid = payload.keys() == {"c", "s"} and all(_is(HEX, v) for v in payload.values())
        if valid:
            for key in payload.values():  # a low-order key raises ValueError
                probe = X25519PublicKey.from_public_bytes(bytes.fromhex(key))
                X25519PrivateKey.generate().exchange(probe)
    elif step == "shares":
        others = set(sets["keys"]) - {sender}
        valid = payload.keys() == {"to"} and _by_index(
            payload["to"], others, lambda v: _bytes(v, 2 * SHARE + 16)
        )
    elif step == "masked":
        size = len(terms["statistics"])
        valid = payload.keys() == {"vector"}
        vector = int.from_bytes(_bytes(payload.get("vector"), LANE * size), "little")
        valid = valid and vector & _lanes(2**BITS - 1, size) == vector
    elif step == "confirm":
        # Compared as signed text: 1.0 equals 1 in Python, but the peers would refuse it.
        if canonical(payload) != canonical({"shared": sets["shares"], "masked": sets["masked"]}):
            raise Refused("inconsistent_view")
        valid = True
    else:
        lost = set(sets["shares"]) - set(sets["masked"])
        valid = (
            payload.keys() == {"s", "b"}
            and _by_index(payload["s"], lost, _share)
            and _by_index(payload["b"], sets["masked"], _share)
        )
    if not valid:
        raise Refused("invalid_payload")


def weights(points: list[int], prime: int = PRIME) -> list[int]:
    """Lagrange coefficients that give the value at zero of a polynomial known at `points`."""
    result = []
    for i in points:
        top = bottom = 1
        for j in points:
            if j != i:
                top = top * j % prime
                bottom = bottom * (j - i) % prime
        result.append(top * pow(bottom, -1, prime) % prime)
    return result


def _secret(shares, coefficients):
    value = sum(w * int(s, 16) for w, s in zip(coefficients, shares, strict=True)) % PRIME
    if value >= 2**256:
        raise Refused("inconsistent_shares")
    return value.to_bytes(32, "big")


def total(
    terms: Data, plan: Plan, sets: Data, keys: Data, masked: Data, unmask: Data
) -> dict[str, int]:
    """Remove every mask from the sum. `keys`, `masked` and `unmask` are payloads by index."""
    size, present = len(terms["statistics"]), sets["masked"]
    helpers = sorted(unmask)[: terms["threshold"]]
    coefficients = weights(helpers)
    result = 0
    for i in present:
        vector = int.from_bytes(b64decode(masked[i]["vector"]), "little")
        own = _secret([unmask[h]["b"][str(i)] for h in helpers], coefficients)
        result = subtract(add(result, vector, size), mask(own, size), size)
    for lost in sorted(set(sets["shares"]) - set(present)):
        secret = X25519PrivateKey.from_private_bytes(
            _secret([unmask[h]["s"][str(lost)] for h in helpers], coefficients)
        )
        if secret.public_key().public_bytes_raw().hex() != keys[lost]["s"]:
            raise Refused("inconsistent_shares")
        for i in present:
            pair = mask(pair_seed(secret, keys[i]["s"], plan, i, lost), size)
            # The larger index of a pair added the mask, the smaller one subtracted it.
            result = subtract(result, pair, size) if i > lost else add(result, pair, size)
    values = unpack(result, size)
    if any(abs(v) >= plan.bound for v in values):
        raise Refused("inconsistent_shares")
    return dict(zip(terms["statistics"], values, strict=True))
