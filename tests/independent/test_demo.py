from hashlib import sha256

import pytest


def test_observer_recomputes_amount_and_binds_proof_to_bytes():
    from demos.local_agent import inspect_invoice

    result = inspect_invoice("A", b'{"id":"A","total_cents":425}', [(2, 200), (1, 25)])
    assert result["sha256"] == sha256(b'{"id":"A","total_cents":425}').hexdigest()
    for payload in [
        b'{"id":"A","total_cents":true}',
        b'{"id":"B","total_cents":1}',
        b'{"id":"A","total_cents":10}',
        b'{"id":"A","total_cents":-1,"total_cents":1}',
    ]:
        assert inspect_invoice("A", payload, [(1, 1)]) == {"item": "A", "status": "failed"}


def test_ollama_local_only():
    from demos.local_agent import require_local

    for model in ["cloud:latest", "qwen:cloud", "demo:latest"]:
        with pytest.raises(ValueError):
            require_local(
                model, [{"name": "cloud:latest", "remote_host": "remote"}, {"name": "qwen:cloud"}]
            )
