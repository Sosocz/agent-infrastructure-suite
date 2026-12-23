"""Digests already stored in receipts must keep their exact bytes."""

import json
from hashlib import sha256

import pytest

from backend import canonical, history, qualification
from backend.engines import flow

CORPUS = [
    {"b": 1, "a": [True, None, "x"]},
    {"é": "naïve — 知識", "z": {"y": -(2**53), "x": '\u2028\n"\\'}},
    ["\U0001f600", "", 0, 1.5, 1e-7, 1e22, -0.0],
    [],
]


@pytest.mark.parametrize("value", CORPUS)
def test_encodings_keep_historical_bytes(db, value):
    from backend.modules import agent_economics, certification

    ascii_bytes = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    utf8_bytes = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()
    assert canonical.ascii_v1(value) == ascii_bytes
    assert canonical.utf8_v1(value) == utf8_bytes
    for fn in (flow.digest, qualification.digest, agent_economics._credit_digest):
        assert fn(value) == sha256(ascii_bytes).hexdigest()
    assert certification.digest(value) == sha256(utf8_bytes).hexdigest()


def test_known_digest_and_non_json_numbers_refused():
    assert canonical.ascii_digest({"a": "é"}) != canonical.utf8_digest({"a": "é"})
    assert canonical.utf8_digest({}) == sha256(b"{}").hexdigest()
    for bad in (float("nan"), float("inf")):
        for fn in (canonical.ascii_digest, canonical.utf8_digest):
            with pytest.raises(ValueError):
                fn([bad])
    assert history.utf8_digest is canonical.utf8_digest
