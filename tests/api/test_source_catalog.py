from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from ais_client import Client

from tests.api.test_sdk_products import URL, transport  # noqa:F401


def describe(api, *, name="source", version="v1", capability="weather"):
    source = api(
        "POST",
        "knowledge",
        {"source": name, "version": version, "ttl_seconds": 3600},
        modules=("knowledge",),
    )["id"]
    return {
        "source_id": source,
        "source_version": version,
        "capabilities": [capability],
        "media_type": "application/json",
        "declared_license": "LicenseRef-Owner-Approval",
    }


def test_catalog_discovers_metadata_and_revalidates_source(api):
    opts = {"modules": ("knowledge",)}
    spec = describe(api)
    receipt = api("POST", "knowledge/catalog", spec, **opts)
    assert api("POST", "knowledge/catalog", spec, **opts) == receipt
    result = api("GET", "knowledge/catalog?capability=weather", role="reader", **opts)
    assert result["can_execute"] is False
    assert result["items"][0]["id"] == receipt["id"]
    assert result["items"][0]["validity"]["usable"] is True
    assert "content" not in result["items"][0]
    assert api("GET", "knowledge/catalog?capability=other", **opts)["items"] == []
    api("POST", "knowledge/" + spec["source_id"] + "/refresh", {"version": "v2"}, **opts)
    changed = api("GET", "knowledge/catalog", **opts)["items"][0]
    assert changed["validity"]["usable"] is False
    assert changed["validity"]["status"] == "revalidate"
    api("POST", "knowledge/catalog", spec, code=409, **opts)
    api("POST", "knowledge/catalog", spec | {"source_version": "v2"}, **opts)
    api("POST", "knowledge/" + spec["source_id"] + "/invalidate", {}, **opts)
    assert all(
        not item["validity"]["usable"] for item in api("GET", "knowledge/catalog", **opts)["items"]
    )


def test_catalog_scopes_roles_tenants_and_pagination(api):
    opts = {"modules": ("knowledge",)}
    spec = describe(api)
    api("POST", "knowledge/catalog", spec, **opts)
    api("POST", "knowledge/catalog", spec, role="reader", code=403, **opts)
    api("POST", "knowledge/catalog", spec, tenant=uuid4().hex, code=404, **opts)
    assert api("GET", "knowledge/catalog", tenant=uuid4().hex, **opts)["items"] == []
    api(
        "POST",
        "knowledge/catalog",
        spec | {"capabilities": ["weather", "weather"]},
        code=422,
        **opts,
    )
    api("POST", "knowledge/catalog", describe(api, name="second"), **opts)
    first = api("GET", "knowledge/catalog?limit=1", **opts)
    second = api("GET", "knowledge/catalog?limit=1&offset=1", **opts)
    assert first["has_more"] is True and second["has_more"] is False
    assert first["items"][0]["id"] != second["items"][0]["id"]


def test_concurrent_catalog_registration_is_content_addressed(api):
    spec = describe(api)

    def register(_):
        return api("POST", "knowledge/catalog", spec, modules=("knowledge",))

    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(register, range(4)))
    assert rows == [rows[0]] * 4
    assert len(api("GET", "knowledge/catalog", modules=("knowledge",))["items"]) == 1


def test_catalog_public_sdk_rechecks_invalidation(db, transport):  # noqa:F811
    from backend.core import issue

    _, key = issue(uuid4().hex, "manager", ["knowledge"])
    with Client(URL, key, transport=transport) as client:
        source = client.knowledge.create(source="measurement", version="v1", ttl_seconds=3600)["id"]
        receipt = client.knowledge.register_source_description(
            {
                "source_id": source,
                "source_version": "v1",
                "capabilities": ["measurement"],
                "media_type": "application/json",
                "declared_license": "LicenseRef-Owner-Approval",
            }
        )
        listing = client.knowledge.discover_sources(capability="measurement")
        assert listing["items"][0]["id"] == receipt["id"]
        assert listing["items"][0]["validity"]["usable"] is True
        client.knowledge.invalidate(source)
        assert client.knowledge.discover_sources()["items"][0]["validity"]["usable"] is False
