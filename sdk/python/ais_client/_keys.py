"""Ed25519 public keys that identify someone. This file is identical in the server and the SDK."""

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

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
