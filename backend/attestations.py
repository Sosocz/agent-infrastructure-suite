"""AIS certificates v1/v3 (exhaustive) and v2/v4/v5 (statistical). Standalone DSSE verification, no API or
database imports."""

import argparse
import json
import re
from base64 import b64decode, b64encode
from fractions import Fraction
from hashlib import sha256
from math import ceil, prod
from pathlib import Path
from typing import Annotated, Literal, get_args

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from pydantic import BaseModel, ConfigDict, Field
from securesystemslib.dsse import Envelope
from securesystemslib.exceptions import VerificationError
from securesystemslib.signer import CryptoSigner, SSlibKey

MEDIA = "application/vnd.ais.mission-certificate.v1+json"
SCHEMA = "ais.mission-certificate/1"
# v2 = statistical certification (R15). Exhaustive certificates stay v1, byte for byte, so a v1-only
# verifier can never mistake a statistical guarantee for an exhaustive one: it refuses v2 outright.
MEDIA_V2 = "application/vnd.ais.mission-certificate.v2+json"
SCHEMA_V2 = "ais.mission-certificate/2"
MEDIA_V3 = "application/vnd.ais.mission-certificate.v3+json"
MEDIA_V4 = "application/vnd.ais.mission-certificate.v4+json"
MEDIA_V5 = "application/vnd.ais.mission-certificate.v5+json"
Hex = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Count = Annotated[str, Field(pattern=r"^(0|[1-9][0-9]{0,99})$")]
Identity = Annotated[str, Field(pattern=r"^[a-zA-Z0-9._:/-]{1,128}$")]


# Same text as backend/engines/keys.py: this file also runs alone.
FIELD = 2**255 - 19
# y coordinates of the eight points of small order. Under such a key anyone can produce a valid
# signature, so it proves nothing about its owner and lets the owner disown what was signed.
SMALL_ORDER = {
    0,
    1,
    FIELD - 1,
    2707385501144840649318225287225658788936804267575313519463743609750303402022,
    55188659117513257062467267217118295137698188065244968500265048394206261417927,
}


def signing_key(public: str | bytes) -> Ed25519PublicKey:
    """Load a key given as 64 hexadecimal digits or 32 bytes. ValueError if it identifies nobody."""
    raw = bytes.fromhex(public) if isinstance(public, str) else public
    y = int.from_bytes(raw, "little") & (2**255 - 1)
    if len(raw) != 32 or y >= FIELD or y in SMALL_ORDER:
        raise ValueError("weak_public_key")
    return Ed25519PublicKey.from_public_bytes(raw)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Signature(Strict):
    keyid: Hex
    sig: Annotated[str, Field(min_length=88, max_length=88)]


class SignedCertificate(Strict):
    payloadType: Literal[
        "application/vnd.ais.mission-certificate.v1+json",
        "application/vnd.ais.mission-certificate.v2+json",
        "application/vnd.ais.mission-certificate.v3+json",
        "application/vnd.ais.mission-certificate.v4+json",
        "application/vnd.ais.mission-certificate.v5+json",
    ]
    payload: Annotated[str, Field(min_length=1, max_length=2_000_000)]
    signatures: list[Signature] = Field(min_length=1, max_length=1)


class Authority(Strict):
    organization: Identity
    public_key: Hex
    state: Literal["active", "retired", "revoked"]

    @property
    def kid(self):
        return sha256(bytes.fromhex(self.public_key)).hexdigest()


class Registry(Strict):
    keys: list[Authority] = Field(min_length=1, max_length=4096)

    def lookup(self, org, kid):
        found = [key for key in self.keys if key.organization == org and key.kid == kid]
        if len(found) != 1:
            raise ValueError("untrusted_or_ambiguous_key")
        return found[0]


class CertificateScope(Strict):
    revision: Identity
    data_version: Identity
    rule_version: Identity


class Ratio(Strict):
    num: Count
    den: Annotated[str, Field(pattern=r"^[1-9][0-9]{0,99}$")]


class Claims(Strict):
    schema_version: Literal["ais.mission-certificate/1"]
    key_id: Hex
    organization: Identity
    job_id: Identity
    scope: CertificateScope | None
    policy: Literal["3"]
    rules_version: Annotated[str, Field(pattern=r"^missions/3\+[0-9]+\.[0-9]+\.[0-9]+$")]
    issued_at: str
    closed_at: str
    contract_digest: Hex
    manifest_digest: Hex
    snapshot_digest: Hex
    evidence_digest: Hex
    event_count: Count
    journal_offset: Count | None
    decision: Literal["accept", "reject", "pending"]
    checks: dict[str, bool | None]
    rules: dict[str, str | bool | None]
    coverage_lower: Ratio
    coverage_upper: Ratio
    cost_lower_micros: Count
    cost_upper_micros: Count | None
    ledger_complete: bool


class Guarantee(Strict):
    """Statistical certification of coverage: never an exhaustive proof, stated as such."""

    kind: Literal["statistical"]
    method: Literal["ppr_confidence_sequence"]
    risk_limit: Annotated[str, Field(pattern=r"^0\.[0-9]{1,9}$")]
    prior_a: Count
    prior_b: Count
    population: Count
    tolerance: Count
    checked: Count
    defects: Count
    state: Literal["certified", "proved", "refuted", "continue", "not_started"]
    seed_digest: Hex | None


class ClaimsV2(Claims):
    schema_version: Literal["ais.mission-certificate/2"]
    guarantee: Guarantee


class ObservedScope(CertificateScope):
    observer: Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
    separation: Literal[
        "same_member_explicit", "distinct_member", "operator_issued", "mixed_issuer_explicit"
    ]


class ClaimsV3(Claims):
    schema_version: Literal["ais.mission-certificate/3"]
    scope: ObservedScope


class ClaimsV4(ClaimsV2):
    schema_version: Literal["ais.mission-certificate/4"]
    scope: ObservedScope


class Group(Strict):
    name: Identity
    population: Count
    tolerance: Count
    checked: Count
    defects: Count
    risk_limit: Annotated[str, Field(pattern=r"^0\.[0-9]{1,9}$")]


class Stratified(Guarantee):
    method: Literal["stratified_ppr_v1"]
    strata: list[Group] = Field(min_length=1, max_length=128)


class ClaimsV5(ClaimsV3):
    schema_version: Literal["ais.mission-certificate/5"]
    guarantee: Stratified


PROFILES = {
    MEDIA: Claims,
    MEDIA_V2: ClaimsV2,
    MEDIA_V3: ClaimsV3,
    MEDIA_V4: ClaimsV4,
    MEDIA_V5: ClaimsV5,
}


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate_field")
    return result


def parse(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)


def _product(first, count):
    # Balanced products keep the offline verifier independent of scipy and of the backend.
    if count <= 32:
        return prod(range(first, first + count))
    left = count // 2
    return _product(first, left) * _product(first + left, count - left)


def audit_verdict(g, minimum, *, group=False):
    """Exact finite-population PPR, using factorial ratios with at most t factors."""
    n, m, t, k, a, b = (
        int(g[key])
        for key in ("population", "tolerance", "checked", "defects", "prior_a", "prior_b")
    )
    risk = Fraction(g["risk_limit"])
    if not isinstance(minimum, str) or not re.fullmatch(
        r"0\.[0-9]{1,9}|[1-9][0-9]?(?:\.[0-9]{1,2})?E-[789]", minimum
    ):
        raise ValueError("invalid_statistical_threshold")
    target = Fraction(minimum)
    if not (
        1 <= n <= 100_000
        and 0 <= k <= t <= n
        and 1 <= a <= 10**6
        and 1 <= b <= 10**6
        and 0 < risk <= Fraction(1, 5)
        and 0 < target < 1
        and 0 <= m < n
        and (group or m == n - ceil(n * target))
    ):
        raise ValueError("invalid_statistical_policy")
    if "strata" in g:
        groups = g["strata"]
        if (
            len({item["name"] for item in groups}) != len(groups)
            or any(
                sum(int(item[key]) for item in groups) != int(g[key])
                for key in ("population", "checked", "defects")
            )
            or sum(int(item["tolerance"]) for item in groups) > m
            or sum(Fraction(item["risk_limit"]) for item in groups) > risk
            or g["seed_digest"] is None
        ):
            raise ValueError("invalid_partition")
        common = {key: g[key] for key in ("prior_a", "prior_b", "seed_digest")}
        results = {audit_verdict(common | item, minimum, group=True) for item in groups}
        return next(s for s in ("refuted", "continue", "certified", "proved") if s in results)
    if g["seed_digest"] is None:
        if t:
            raise ValueError("uncommitted_sample")
        return "not_started"
    if k > m:
        return "refuted"
    if t - k >= n - m:
        return "proved"
    if t == 0:
        return "continue"
    # f(x+1) >= f(x) iff t*(x+1) <= k*(n+1), on the feasible null support.
    x = min(n - t + k, max(m + 1, k * (n + 1) // t))
    lhs = _product(x - k + 1, k) * _product(n - x - t + k + 1, t - k) * _product(a + b, t)
    rhs = _product(n - t + 1, t) * _product(a, k) * _product(b, t - k)
    return "certified" if lhs * risk.denominator <= rhs * risk.numerator else "continue"


def check_semantics(claims):
    """Rules every signed certificate must satisfy. Shared by the signer and the verifier."""
    checks = claims["checks"]
    expected = (
        "reject" if False in checks.values() else "pending" if None in checks.values() else "accept"
    )
    if claims["decision"] != expected or any(
        checks.get(k) is not True for k in ("closed", "replay", "not_revoked")
    ):
        raise ValueError("inconsistent_decision")
    # The two guarantees never mix: exhaustive coverage check xor sample audit check.
    guarantee = claims.get("guarantee")
    if guarantee is None:
        if "coverage" not in checks or "sample_audit" in checks:
            raise ValueError("inconsistent_guarantee")
        return
    sound = guarantee["state"] in ("certified", "proved")
    if (
        "coverage" in checks
        or checks.get("sample_audit") is not sound
        or audit_verdict(guarantee, claims["rules"].get("minimum_coverage")) != guarantee["state"]
        or int(guarantee["checked"]) > int(guarantee["population"])
        or int(guarantee["tolerance"]) >= int(guarantee["population"])
        or (guarantee["seed_digest"] is None) != (guarantee["state"] == "not_started")
    ):
        raise ValueError("inconsistent_guarantee")


def sign(facts, private, registry):
    if not isinstance(private, Ed25519PrivateKey):
        raise TypeError("ed25519_required")
    public = private.public_key()
    kid = sha256(public.public_bytes_raw()).hexdigest()
    if registry.lookup(facts["organization"], kid).state != "active":
        raise ValueError("inactive_signer")
    statistical = "guarantee" in facts
    if "separation" in (facts.get("scope") or {}):
        media = MEDIA_V4 if statistical else MEDIA_V3
    else:
        media = MEDIA_V2 if statistical else MEDIA
    if statistical and "strata" in facts["guarantee"]:
        media = MEDIA_V5
    model = PROFILES[media]
    schema = get_args(model.model_fields["schema_version"].annotation)[0]
    claims = model.model_validate({**facts, "key_id": kid, "schema_version": schema})
    # Never sign what an independent verifier must refuse.
    check_semantics(claims.model_dump())
    # DSSE authenticates these exact bytes. Verification never reserializes the claims.
    envelope = Envelope(claims.model_dump_json().encode("utf-8"), media, {})
    envelope.sign(CryptoSigner(private, SSlibKey.from_crypto(public, keyid=kid)))
    return SignedCertificate.model_validate(envelope.to_dict())


def verify(document, registry, *, organization, job_id, scope):
    signed = SignedCertificate.model_validate(document)
    signature = signed.signatures[0]
    key = registry.lookup(organization, signature.keyid)
    for encoded in (signed.payload, signature.sig):
        if b64encode(b64decode(encoded, validate=True)).decode() != encoded:
            raise ValueError("invalid_base64")
    env = Envelope.from_dict(signed.model_dump())
    public = signing_key(key.public_key)
    try:
        env.verify([SSlibKey.from_crypto(public, keyid=key.kid)], threshold=1)
    except VerificationError as exc:
        raise ValueError("invalid_signature") from exc
    model = PROFILES[signed.payloadType].model_validate(parse(env.payload))
    # One accepted byte form per claim set: the signer's serialization. This closes parser
    # differentials between verifiers (duplicate keys, whitespace, key order).
    if model.model_dump_json().encode("utf-8") != env.payload:
        raise ValueError("non_canonical_payload")
    claims = model.model_dump()
    if (claims["organization"], claims["job_id"], claims["scope"], claims["key_id"]) != (
        organization,
        job_id,
        scope,
        key.kid,
    ):
        raise ValueError("wrong_scope_or_key")
    check_semantics(claims)
    return {
        "signature_valid": True,
        "key_state": key.state,
        "current_validity": "revoked" if key.state == "revoked" else "unknown",
        "claims": claims,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Verify an AIS DSSE export against a separate trust registry."
    )
    parser.add_argument("certificate", type=Path)
    parser.add_argument("--trust", type=Path, required=True)
    parser.add_argument("--organization", required=True)
    parser.add_argument("--job", required=True)
    parser.add_argument("--scope", required=True, help="Expected scope as JSON, or null")
    args = parser.parse_args()
    try:
        result = verify(
            parse(args.certificate.read_bytes()),
            Registry.model_validate(parse(args.trust.read_bytes())),
            organization=args.organization,
            job_id=args.job,
            scope=parse(args.scope.encode()),
        )
    except (ValueError, OSError, RecursionError):
        parser.exit(1, "Invalid certificate, expectation or trust registry.\n")
    print(json.dumps(result, ensure_ascii=True))
    return 2 if result["key_state"] != "active" else 0


if __name__ == "__main__":
    raise SystemExit(main())
