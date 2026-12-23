"""Canonical JSON encodings behind stored digests. Bytes are part of existing receipts.

`ascii_v1` escapes non-ASCII text, `utf8_v1` keeps it. Both existed before this module under
several private helpers; a value containing non-ASCII text therefore has two valid digests and
each call site must keep the one it already published. Both refuse NaN and infinities, which
are not JSON. A single future format would be RFC 8785, under a new name.
"""

import json
from hashlib import sha256


def ascii_v1(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def utf8_v1(value):
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def ascii_digest(value):
    return sha256(ascii_v1(value)).hexdigest()


def utf8_digest(value):
    return sha256(utf8_v1(value)).hexdigest()
