"""Experimental relative embeddings over the existing AIS Transfer artifact interface.

Supply paired anchors in the same order at both ends. The model embeddings may
have different widths. Send the resulting arguments to ais_import_transfer, or
POST {**args["manifest"], "content_b64": args["content_b64"]} to /v1/transfers/import.
Set retain=True only to persist the packet for later tenant-scoped retrieval.
"""

import base64
import hashlib
import math
import re


def _unit(values):
    if not 1 <= len(values) <= 8192 or not all(math.isfinite(x) for x in values):
        raise ValueError("invalid embedding")
    norm = math.hypot(*values)
    if not norm or not math.isfinite(norm):
        raise ValueError("invalid norm")
    return [x / norm for x in values]


def _signature(vector, anchors):
    if not 1 <= len(anchors) <= 256:
        raise ValueError("expected 1 to 256 ordered anchors")
    unit = _unit(vector)
    result = []
    for anchor in anchors:
        direction = _unit(anchor)
        cosine = sum(x * y for x, y in zip(unit, direction, strict=True))
        result.append(127 + round(127 * max(-1, min(1, cosine))))
    return bytes(result)


def prepare(vector, anchors, alignment_id, *, retain=False):
    """alignment_id identifies the agreed anchor pairing and both model revisions."""
    if not re.fullmatch(r"[a-z0-9._-]{1,64}", alignment_id):
        raise ValueError("invalid alignment identifier")
    key = "relative-cosine-v1/" + alignment_id
    data = _signature(vector, anchors)
    encoded = base64.b64encode(data).decode("ascii")
    arguments = {
        "manifest": {
            "goal": "Experimental candidate retrieval",
            "dependencies": {key: [], "retrieve": [key]},
            "completed": [key],
            "artifacts": {key: hashlib.sha256(data).hexdigest()},
        },
        "content_b64": {key: encoded},
    }
    if retain:
        arguments["manifest"]["relative_signature"] = {
            "profile": "relative-cosine-v1",
            "alignment_id": alignment_id,
            "content_b64": encoded,
        }
    return arguments


def retrieve(arguments, candidates, anchors, alignment_id):
    """Return nearest candidate index by squared relative-signature distance."""
    key = "relative-cosine-v1/" + alignment_id
    manifest = arguments["manifest"]
    if "content_b64" in arguments:
        encoded = arguments["content_b64"].get(key)
    else:
        packet = manifest.get("relative_signature") or {}
        if (
            packet.get("profile") != "relative-cosine-v1"
            or packet.get("alignment_id") != alignment_id
        ):
            raise ValueError("relative signature missing or alignment differs")
        encoded = packet.get("content_b64")
    if not isinstance(encoded, str) or not 1 <= len(encoded) <= 344:
        raise ValueError("missing or oversized relative signature")
    data = base64.b64decode(encoded, validate=True)
    if (
        len(data) != len(anchors)
        or not data
        or 255 in data
        or arguments["manifest"]["artifacts"].get(key) != hashlib.sha256(data).hexdigest()
    ):
        raise ValueError("incompatible or damaged relative signature")

    def distance(candidate):
        values = _signature(candidate, anchors)
        return sum((x - y) ** 2 for x, y in zip(data, values, strict=True))

    return min(enumerate(candidates), key=lambda item: distance(item[1]))[0]
