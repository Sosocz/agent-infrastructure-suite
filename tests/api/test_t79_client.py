"""Cross-product authorization under concurrent use, revocation and stale continuations."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from ais_client import APIError, Client, mcp

from tests.api.test_sdk_products import URL, transport  # noqa:F401
from tests.test_preview_engine import model


@pytest.fixture
def scenario(transport):  # noqa:F811
    from backend.core import issue

    org = uuid4().hex
    with ExitStack() as stack:

        def key(role, modules, tenant=org):
            kid, secret = issue(tenant, role, modules)
            return kid, stack.enter_context(Client(URL, secret, transport=transport))

        manager_id, manager = key("manager", ["audit", "sync"])
        user_id, user = key("agent", ["sync"])
        other_id, other = key("agent", ["sync"])
        _, foreign = key("manager", ["audit", "sync"], uuid4().hex)
        now = datetime.now(UTC)
        receipt = manager.preview(model() | {"request_id": "case"})
        root = manager.create_flow_tree(
            {
                "request_id": "work",
                "flow": "root",
                "rights": ["preview.read_state"],
                "budget": 3,
                "deadline": (now + timedelta(hours=1)).isoformat(),
            }
        )
        tree = root["tree"]
        manager.flow_operation(
            tree,
            {
                "op": "spawn",
                "parent": "root",
                "child": "child",
                "epoch": 1,
                "holder": user_id,
                "rights": ["preview.read_state"],
                "budget": 2,
            },
        )
        spec = {
            "request_id": "grant",
            "tree": tree,
            "node": "child",
            "epoch": 1,
            "beneficiary": user_id,
            "preview_id": receipt["id"],
            "alternative": "both",
            "scenario": "partial",
            "expires_at": (now + timedelta(minutes=30)).isoformat(),
        }
        yield manager, user, other, foreign, spec, manager_id, other_id


def fails(code, fn, *args):
    with pytest.raises(APIError) as err:
        fn(*args)
    assert err.value.status == code


def test_single_use_and_no_authority_from_public_digest(scenario):
    manager, user, other, foreign, spec, _, _ = scenario
    fails(403, user.preview_result, spec["preview_id"])
    grant = manager.grant_preview_state(spec)
    assert manager.grant_preview_state(spec) == grant
    fails(409, manager.grant_preview_state, spec | {"scenario": "nominal"})
    gid = grant["id"]
    for actor in (other, foreign):
        fails(404, actor.use_preview_grant, gid)

    def use(_):
        try:
            return user.use_preview_grant(gid)
        except APIError as error:
            assert error.status == 409
            return None

    with ThreadPoolExecutor(6) as pool:
        results = [r for r in pool.map(use, range(6)) if r]
    assert len(results) == 1
    item = results[0]
    assert item["state"] == "partial" and not item["can_execute"]
    assert set(item) == {"state", "proof", "can_execute"} and "catalog" not in str(item)
    assert item["proof"]["actor"] == spec["beneficiary"]
    assert user.flow_tree(spec["tree"])["flows"]["child"]["spent"] == 1
    fails(409, manager.revoke_preview_grant, gid)


def test_manager_revocation_and_mcp_visibility(scenario):
    manager, user, _, _, spec, _, _ = scenario
    tools = {t["name"] for t in mcp.describe(user)}
    assert "ais_sync_use_preview_grant" in tools and "ais_sync_grant_preview_state" not in tools
    grant = mcp.call_tool(manager, "ais_sync_grant_preview_state", spec)["structuredContent"]
    arg = {"grant_id": grant["id"]}
    assert (
        mcp.call_tool(manager, "ais_sync_revoke_preview_grant", arg)["structuredContent"]["status"]
        == "revoked"
    )
    assert mcp.call_tool(user, "ais_sync_use_preview_grant", arg)["isError"]
    assert manager.grant_preview_state(spec)["status"] == "revoked"
    assert user.flow_tree(spec["tree"])["effects"] == 0


def test_revoked_authority_blocks_use(scenario):
    from backend.core import revoke

    manager, user, _, _, spec, issuer, _ = scenario
    grant = manager.grant_preview_state(spec)
    revoke(issuer)
    fails(403, user.use_preview_grant, grant["id"])
    assert user.flow_tree(spec["tree"])["effects"] == 0


def test_flow_revocation_blocks_use(scenario):
    manager, user, _, _, spec, _, _ = scenario
    gid = manager.grant_preview_state(spec)["id"]
    manager.flow_operation(
        spec["tree"],
        {
            "op": "revoke",
            "via": "root",
            "epoch": 1,
            "flow": "child",
            "rights": ["preview.read_state"],
        },
    )
    fails(403, user.use_preview_grant, gid)
    assert user.flow_tree(spec["tree"])["effects"] == 0


def test_public_continuation_does_not_transfer_access(scenario):
    manager, user, other, _, spec, _, other_id = scenario
    gid = manager.grant_preview_state(spec)["id"]
    tree = spec["tree"]
    sealed = user.flow_operation(
        tree,
        {
            "op": "suspend",
            "flow": "child",
            "epoch": 1,
            "heirs": [other_id],
            "state_sha256": "b" * 64,
        },
    )
    resume = {
        "op": "resume",
        "flow": "child",
        "epoch": sealed["epoch"],
        "continuation_sha256": sealed["continuation_sha256"],
    }
    fails(403, user.flow_operation, tree, resume)
    other.flow_operation(tree, resume)
    fails(404, other.use_preview_grant, gid)
    fails(409, user.use_preview_grant, gid)
    assert user.flow_tree(tree)["effects"] == 0


def test_expiration_after_lock_rolls_back(scenario, monkeypatch):
    from backend.modules import flow

    manager, user, _, _, spec, _, _ = scenario
    gid = manager.grant_preview_state(spec)["id"]
    now = flow.now_us
    ticks = iter([0, 31 * 60 * 1000000])
    monkeypatch.setattr(flow, "now_us", lambda ctx: now(ctx) + next(ticks))
    fails(409, user.use_preview_grant, gid)
    assert user.flow_tree(spec["tree"])["effects"] == 0


def test_same_holder_new_epoch_must_renew_grant(scenario):
    manager, user, _, _, spec, _, _ = scenario
    gid = manager.grant_preview_state(spec)["id"]
    tree = spec["tree"]
    sealed = user.flow_operation(
        tree,
        {
            "op": "suspend",
            "flow": "child",
            "epoch": 1,
            "heirs": [spec["beneficiary"]],
            "state_sha256": "b" * 64,
        },
    )
    resumed = user.flow_operation(
        tree,
        {
            "op": "resume",
            "flow": "child",
            "epoch": sealed["epoch"],
            "continuation_sha256": sealed["continuation_sha256"],
        },
    )
    fails(409, user.use_preview_grant, gid)
    assert user.flow_tree(tree)["effects"] == 0
    renewed = manager.grant_preview_state(spec | {"request_id": "new", "epoch": resumed["epoch"]})
    assert user.use_preview_grant(renewed["id"])["state"] == "partial"


def test_identical_flow_effect_cannot_authorize_read(scenario, monkeypatch):
    from backend.modules import preview_grants as grants

    manager, user, _, _, spec, _, _ = scenario
    key = uuid4()
    monkeypatch.setattr(grants, "uuid4", lambda: key)
    gid = manager.grant_preview_state(spec)["id"]
    payload = grants.Grant.model_validate(spec).model_dump(mode="json")
    user.flow_operation(
        spec["tree"],
        {
            "op": "effect",
            "flow": "child",
            "epoch": 1,
            "key": key.hex,
            "right": grants.RIGHT,
            "cost": 1,
            "payload_sha256": grants.digest(payload),
        },
    )
    fails(409, user.use_preview_grant, gid)
    assert user.flow_tree(spec["tree"])["effects"] == 1
    assert manager.revoke_preview_grant(gid)["status"] == "revoked"
