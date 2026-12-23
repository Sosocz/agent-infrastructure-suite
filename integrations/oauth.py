"""Offline, single-principal MCP resource server profile. No authorization server."""

from dataclasses import dataclass

import jwt
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from mcp.server.auth.routes import build_resource_metadata_url, create_protected_resource_routes
from pydantic import AnyHttpUrl


@dataclass(frozen=True)
class Resource:
    issuer: str
    audience: str
    subject: str
    client_id: str
    scope: str
    public_key: bytes

    def __post_init__(self):
        issuer = AnyHttpUrl(self.issuer)
        if (
            issuer.scheme != "https"
            or issuer.username
            or issuer.password
            or issuer.query
            or issuer.fragment
            or not all((self.subject, self.client_id, self.scope))
        ):
            raise ValueError("invalid issuer or principal")
        key = load_pem_public_key(self.public_key)
        if not isinstance(key, RSAPublicKey) or key.key_size < 2048:
            raise ValueError("RSA public key required")

    def routes(self):
        return create_protected_resource_routes(
            AnyHttpUrl(self.audience), [AnyHttpUrl(self.issuer)], scopes_supported=[self.scope]
        )

    def challenge(self):
        return (
            f'Bearer resource_metadata="{build_resource_metadata_url(AnyHttpUrl(self.audience))}", '
            f'scope="{self.scope}"'
        )

    def status(self, authorization):
        claims = verified_claims(
            authorization, self.public_key, self.issuer, self.audience, self.client_id
        )
        if claims is None or claims["sub"] != self.subject:
            return 401
        return 200 if claims.get("scope") == self.scope else 403


def verified_claims(authorization, public_key, issuer, audience, client_id):
    if authorization[:7].lower() != "bearer " or len(authorization) > 8192:
        return None
    raw = authorization[7:]
    try:
        head = jwt.get_unverified_header(raw)
        if head.get("typ") != "at+jwt" or "crit" in head:
            return None
        claims = jwt.decode(
            raw,
            public_key,
            algorithms=["RS256"],
            issuer=issuer,
            audience=audience,
            options={
                "strict_aud": True,
                "require": ["iat", "exp", "iss", "aud", "sub", "client_id", "jti"],
            },
        )
        if (
            not isinstance(claims["jti"], str)
            or not claims["jti"].strip()
            or not isinstance(claims["sub"], str)
            or not claims["sub"].strip()
            or claims["client_id"] != client_id
            or type(claims["exp"]) is not int
            or type(claims["iat"]) is not int
            or not 0 < claims["exp"] - claims["iat"] <= 900
        ):
            return None
        return claims
    except (jwt.PyJWTError, ValueError, TypeError, OverflowError):
        return None
