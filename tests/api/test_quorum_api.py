from uuid import uuid4

from ais_client import Client

from tests.api.test_sdk_products import URL, transport  # noqa:F401


def specification():
    return {
        "request_id": "quorum",
        "graph": {str(i): [root] for i, root in enumerate("aabbc")},
        "origins": {k: k for k in "abc"},
        "evidence": list(map(str, range(5))),
        "quorum": 3,
        "domain_failures": 1,
        "individual_failures": 0,
    }


def test_quorum_saved_scoped_and_replayed(api):
    spec = specification()
    opts = {"modules": ("independence",)}
    saved = api("POST", "independence/quorum", spec, **opts)
    assert saved["result"]["qualified"] is True
    assert api("POST", "independence/quorum", spec, **opts) == saved
    assert api("GET", "independence/" + saved["id"], role="reader", **opts) == saved
    api("GET", "independence/" + saved["id"], tenant=uuid4().hex, code=404, **opts)
    api("POST", "independence/quorum", spec, role="observer", code=403, **opts)
    api("POST", "independence/quorum", spec, modules=("topology",), code=403)
    api("POST", "independence/quorum", spec | {"quorum": 4}, code=409, **opts)
    api("POST", "independence/quorum", spec | {"quorum": True}, code=422, **opts)


def test_quorum_python_sdk(db, transport):  # noqa:F811
    from backend.core import issue

    _, key = issue(uuid4().hex, "manager", ["independence"])
    with Client(URL, key, transport=transport) as client:
        saved = client.qualify_quorum(specification())
        assert saved == client.independence_result(saved["id"])
        assert saved["result"]["qualified"] is True
