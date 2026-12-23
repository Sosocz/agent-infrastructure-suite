"""Offline multi-user authorization boundary. No HTTP listener or upstream secret."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey

from integrations.oauth import Resource, verified_claims


@dataclass(frozen=True)
class Grant:
    account: str
    organization: str
    scope: str


@dataclass(frozen=True)
class TenantPolicy:
    issuer: str
    audience: str
    client_id: str
    scope: str
    keys: Mapping[str, bytes]
    membership: Callable[[str, str, str], Grant | None]

    def authorize(self, authorization: str) -> Grant:
        # A local, operator-provisioned key snapshot. Never fetch a token-supplied URL.
        if len(authorization) > 8192 or authorization[:7].lower() != "bearer ":
            raise PermissionError("invalid credential")
        raw = authorization[7:]
        try:
            head = jwt.get_unverified_header(raw)
            kid = head.get("kid")
            if not isinstance(kid, str) or not kid or any(h in head for h in ("jku", "x5u", "jwk")):
                raise PermissionError("untrusted key")
            key = self.keys[kid]
            # Reuse the local issuer and RSA key constraints, with no configured subject.
            claims = verified_claims(authorization, key, self.issuer, self.audience, self.client_id)
            if claims is None or claims.get("scope") != self.scope:
                raise PermissionError("invalid credential")
            subject = claims["sub"]
            Resource(self.issuer, self.audience, subject, self.client_id, self.scope, key)
            url = urlsplit(self.audience)
            if (
                url.scheme != "https"
                or not url.hostname
                or url.username is not None
                or url.query
                or url.fragment
            ):
                raise PermissionError("invalid resource")
        except (jwt.PyJWTError, KeyError, TypeError, ValueError, OverflowError) as exc:
            raise PermissionError("invalid credential") from exc
        grant = self.membership(self.issuer, subject, self.scope)
        if not grant or not grant.account or not grant.organization or grant.scope != self.scope:
            raise PermissionError("no active membership")
        return grant


def public_keys(jwks):
    """Validate an operator-provided JWKS snapshot before atomic replacement."""
    records = jwks.get("keys") if isinstance(jwks, dict) else None
    if not isinstance(records, list) or not 1 <= len(records) <= 64:
        raise ValueError("invalid JWKS")
    result = {}
    for entry in records:
        if not isinstance(entry, dict):
            raise TypeError("invalid JWK")
        kid = entry.get("kid")
        if (
            not isinstance(kid, str)
            or not kid.strip()
            or kid in result
            or entry.get("kty") != "RSA"
            or entry.get("alg", "RS256") != "RS256"
            or entry.get("use", "sig") != "sig"
            or entry.get("key_ops", ["verify"]) != ["verify"]
            or set(entry) & {"d", "p", "q", "dp", "dq", "qi", "oth"}
        ):
            raise ValueError("invalid signing key")
        key = jwt.algorithms.RSAAlgorithm.from_jwk(entry)
        if not isinstance(key, RSAPublicKey) or key.key_size < 2048:
            raise ValueError("invalid RSA key")
        result[kid] = key.public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    return result
