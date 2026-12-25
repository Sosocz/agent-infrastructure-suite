"""MCP tools as an agent calls them: JSON-RPC handler, SDK, real API and PostgreSQL.

tests/api/test_t76_parity.py only proves which route each tool names. These journeys prove that the
arguments the tool schema asks for are accepted by the API and that the tool returns a result.
"""

import json
from base64 import b64encode
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import uuid4

import pytest
from ais_client import Client, mcp

from tests.api.test_sdk_products import URL, transport  # noqa: F401
from tests.api.test_signed import issuer
from tests.test_preview_engine import model

A, B, C = "a" * 64, "b" * 64, "c" * 64
MODULES = [
    "coverage",
    "contracts",
    "economics",
    "failures",
    "datasets",
    "transfers",
    "experiments",
    "knowledge",
    "verify",
    "audit",
    "sync",
    "independence",
    "topology",
]


def soon(minutes=30):
    return (datetime.now(UTC) + timedelta(minutes=minutes)).isoformat()


def digest(data):
    return sha256(data).hexdigest()


@pytest.fixture
def team(transport, monkeypatch):  # noqa: F811
    from backend import attestations as dsse
    from backend.core import issue
    from backend.modules import certification

    org = uuid4().hex
    private, record = issuer(org)
    monkeypatch.setattr(certification, "signing_key", lambda: private)
    monkeypatch.setattr(certification, "trust_registry", lambda: dsse.Registry(keys=[record]))
    ids, clients = {}, {}
    for name in ("manager", "agent", "agent2", "observer", "observer2", "reviewer"):
        ids[name], secret = issue(org, name.rstrip("2"), MODULES)
        clients[name] = Client(URL, secret, transport=transport)

    def call(who, tool, **arguments):
        client = clients[who]
        listed = {
            t["name"]: t["inputSchema"]
            for t in mcp.handle(client, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})[
                "result"
            ]["tools"]
        }
        schema = listed[tool]  # the role really sees the tool
        assert set(schema["required"]) <= arguments.keys() <= schema["properties"].keys(), tool
        params = {"name": tool, "arguments": arguments}
        out = mcp.handle(
            client, {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": params}
        )["result"]
        assert not out["isError"], (tool, out["content"][0]["text"])
        return json.loads(out["content"][0]["text"])

    call.ids, call.clients = ids, clients
    yield call
    for client in clients.values():
        client.close()


def test_missions_audits_and_certificates(team):
    job = team("manager", "ais_create_job", items={"a": 1, "b": 1})["id"]
    team("manager", "ais_create_contract", job_id=job, minimum_coverage="1")
    team("manager", "ais_set_budget", job_id=job, limit_micros=1000)
    assert team("manager", "ais_missing_items", job_id=job)["items"]
    for item in ("a", "b"):
        data = {"items": [{"item": item, "status": "success", "sha256": A}]}
        event = {"job_id": job, "event_id": item, "data": data}
        team("observer", "ais_record_event", event=event)
    receipt = team("manager", "ais_job_receipt", job_id=job)
    assert receipt["validated"] == receipt["expected"] == 2, receipt
    team("manager", "ais_job_costs", job_id=job)
    team("manager", "ais_close_job", job_id=job)
    team("manager", "ais_certificate", job_id=job)
    assert team("manager", "ais_export_certificate", job_id=job)["signatures"]

    prepared = team(
        "manager",
        "ais_prepare_audit",
        job={"items": {f"i{n}": 1 for n in range(4)}},
        minimum_coverage="0.5",
        risk_limit="0.05",
        consent=True,
        campaign={
            "family": "f",
            "revision": "r1",
            "criterion_sha256": A,
            "budget": "0.05",
            "artifacts": {f"i{n}": B for n in range(4)},
        },
    )
    team("manager", "ais_start_audit", job_id=prepared["id"])


@pytest.mark.parametrize("product", ["verify", "audit"])
def test_assurance_certificates(team, product):
    manifest = {"criterion_sha256": A, "revision": "r1", "artifacts": {"a": B}}
    spec = {"observer": team.ids["observer"], "request_id": "prep"}
    if product == "verify":
        spec |= manifest
    else:
        campaign = manifest | {"family": "f", "budget": "0.05"}
        spec |= {
            "consent": True,
            "campaign": campaign,
            "risk_limit": "0.05",
            "minimum_coverage": "0.5",
        }
    prefix = f"ais_{product}_"
    job = team("manager", prefix + "prepare", **spec)
    if product == "audit":
        team("manager", prefix + "start", job_id=job["id"])
    data = {"items": [{"item": "a", "status": "success", "sha256": B}]}
    event = {"job_id": job["id"], "event_id": "e", "scope": job["scope"], "data": data}
    team("observer", prefix + "observe", event=event)
    assert team("manager", prefix + "finalize", job_id=job["id"])["decision"] == "accept"
    signed = team("manager", prefix + "certificate", job_id=job["id"])
    team("manager", prefix + "check", job_id=job["id"], certificate=signed)


def test_reference_products(team):
    failure = team(
        "manager",
        "ais_record_failure",
        task="pdf",
        environment="linux",
        model="m",
        method="ocr",
        cause="empty",
    )
    # Only attested resolutions are searchable, and attesting is the observer's role.
    team.clients["observer"].failures.resolve(failure["id"], method="scan", sha256=A)
    assert team("manager", "ais_search_failures", query="pdf", environment="linux")

    rows = b64encode(b"rows").decode()
    dataset = team(
        "manager",
        "ais_register_dataset",
        content_b64=rows,
        source="survey",
        license="CC0-1.0",
        personal_data=False,
    )["id"]
    team("manager", "ais_verify_dataset", dataset_id=dataset, content_b64=rows)

    spec = {
        "hypothesis": "decimal",
        "code_sha256": A,
        "image_sha256": B,
        "dataset_sha256": C,
        "model": "m",
        "seed": 3,
        "abs_tol": "0.2",
    }
    run = team("manager", "ais_create_experiment", spec=spec)["id"]
    for series, value in (("reference", 0.1), ("observed", 0.3)):
        team("manager", "ais_add_metrics", experiment_id=run, series=series, values=[value])
    team("manager", "ais_compare_experiment", experiment_id=run)

    fact = team("manager", "ais_create_knowledge", source="lab", version="v1", ttl_seconds=3600)
    team("manager", "ais_knowledge_status", knowledge_id=fact["id"])
    team(
        "manager",
        "ais_register_source_description",
        source_id=fact["id"],
        source_version="v1",
        capabilities=["measurement"],
        media_type="application/json",
        declared_license="CC0-1.0",
    )
    found = team("manager", "ais_discover_sources", capability="measurement")
    assert len(found["items"]) == 1


def test_transfer_revalidation(team):
    content = b"a.txt"
    version = {
        **{k: A for k in ("inputs", "code", "rule", "tool", "parameters", "configuration")},
        "deterministic": True,
        "parents": {},
    }
    manifest = {
        "goal": "review",
        "dependencies": {"a": [], "pending": ["a"]},
        "completed": ["a"],
        "artifacts": {"a": digest(content)},
        "versions": {"a": version},
    }
    sent = team("manager", "ais_export_transfer", manifest=manifest)
    result = team(
        "manager",
        "ais_revalidate_transfer",
        transfer_id=sent["id"],
        current={"a": version},
        authorized=["a"],
        content_b64={"a": b64encode(content).decode()},
    )
    assert result["reusable"] == ["a"]


def workspace(team, *members):
    ids = [team.ids[m] for m in members]
    return team("manager", "ais_sync_create_workspace", request_id=uuid4().hex, members=ids)[
        "workspace"
    ]


def test_sync_task_review_attention_and_messages(team):
    ws = workspace(team, "agent", "reviewer")
    task = {"workspace": ws, "task": "t"}
    team("manager", "ais_sync_add_task", request_id="add", **task, input_sha256=A)
    team("manager", "ais_sync_revise_task", request_id="revise", **task, revision=1, input_sha256=B)
    lease = team("agent", "ais_sync_claim_task", request_id="claim", **task, revision=2)
    fence = task | {"revision": 2, "epoch": lease["epoch"]}
    team("agent", "ais_sync_heartbeat", request_id="beat", **fence)
    team("agent", "ais_sync_submit_result", request_id="submit", **fence, result_sha256=C)
    team("agent", "ais_sync_request_review", request_id="ask", **fence)
    team(
        "reviewer",
        "ais_sync_review",
        request_id="review",
        **fence,
        result_sha256=C,
        verdict="approve",
    )
    assert team("manager", "ais_sync_task_status", **task)["state"] == "reviewed"
    direct = {"to": team.ids["reviewer"], "kind": "handoff"}
    team("agent", "ais_sync_send_message", request_id="m", workspace=ws, text="done", **direct)
    assert team("reviewer", "ais_sync_read_messages", workspace=ws)["messages"]
    inbox = team("reviewer", "ais_sync_inbox", workspace=ws)
    last = max(message["seq"] for message in inbox["messages"])
    team("reviewer", "ais_sync_ack", request_id="ack", workspace=ws, seq=last)
    assert team("reviewer", "ais_sync_inbox", workspace=ws)["messages"] == []
    team("agent", "ais_sync_presence", request_id="here", workspace=ws, status="busy", note="t2")
    other = {"workspace": ws, "task": "t2"}
    team("manager", "ais_sync_add_task", request_id="add2", **other, input_sha256=A)
    lease = team("agent", "ais_sync_claim_task", request_id="c2", **other, revision=1)
    back = other | {"revision": 1, "epoch": lease["epoch"]}
    team("agent", "ais_sync_release_task", request_id="back", **back)

    team(
        "manager",
        "ais_sync_set_attention_policy",
        workspace=ws,
        budget=2,
        interval_seconds=3600,
        discipline="fair",
    )
    team(
        "agent",
        "ais_sync_request_attention",
        workspace=ws,
        request_id="look",
        recipient=team.ids["manager"],
        text="Review the schedule",
        priority=2,
        cost=1,
        deadline=soon(),
    )
    assert team("manager", "ais_sync_drain_attention", workspace=ws)["delivered"]


def test_sync_observation_registry_and_inventory(team):
    ws = workspace(team, "agent", "reviewer")
    asked = team(
        "manager",
        "ais_sync_request_observation",
        request_id="room",
        workspace=ws,
        measurement="temperature",
        unit="celsius",
        max_age_seconds=60,
        deadline=soon(),
    )["id"]
    lease = team(
        "agent", "ais_sync_claim_task", request_id="c", workspace=ws, task=asked, revision=1
    )
    reading = {
        "revision": 1,
        "epoch": lease["epoch"],
        "value": "21.5",
        "observed_at": datetime.now(UTC).isoformat(),
        "evidence_sha256": A,
    }
    team("agent", "ais_sync_collect_observation", observation_id=asked, reading=reading)
    team(
        "reviewer",
        "ais_sync_validate_observation",
        observation_id=asked,
        reading=reading | {"evidence_sha256": B},
    )
    seen = team("manager", "ais_sync_observation_status", observation_id=asked)
    assert seen["observation_verified"]

    named = team(
        "manager",
        "ais_sync_create_workspace",
        request_id="named",
        members=[team.ids["agent"]],
        agent_names={"writer": team.ids["agent"]},
    )["workspace"]
    found = team("manager", "ais_sync_resolve_agent", workspace=named, name="writer")
    assert found["member"] == team.ids["agent"]
    team(
        "manager",
        "ais_sync_set_agent_names",
        request_id="rename",
        workspace=named,
        directory_revision=found["directory_revision"],
        agent_names={"editor": team.ids["agent"]},
    )
    [match] = team("agent", "ais_sync_find_agent", name="editor")["agents"]
    assert (match["workspace"], match["member"]) == (named, team.ids["agent"])
    assert team("agent", "ais_sync_find_agent", name="writer")["agents"] == []
    team("agent", "ais_sync_reserve", request_id="lock", workspace=ws, resources=["vm"])
    team(
        "agent",
        "ais_sync_register_capability",
        workspace=ws,
        offer={
            "resource": "vm",
            "epoch": 1,
            "capability": "summarize",
            "version": "2.1",
            "protocol": "mcp",
            "unit_cost_micros": 200,
            "max_units": 10,
        },
    )
    team("manager", "ais_sync_reservation_flow", workspace=ws, resources=["vm"])
    seen = {
        "resource": "vm",
        "owner": team.ids["agent"],
        "epoch": 1,
        "observed_at": datetime.now(UTC).isoformat(),
        "exists": True,
    }
    team(
        "manager",
        "ais_sync_inspect_lifecycle",
        workspace=ws,
        observations=[seen],
        max_age_seconds=60,
    )
    stored = team(
        "manager", "ais_sync_submit_resource_inventory", workspace=ws, observations=[seen]
    )
    team(
        "manager",
        "ais_sync_inspect_resource_inventory",
        workspace=ws,
        inventory=stored["id"],
        max_age_seconds=60,
    )


def test_sync_exchange(team):
    ws = workspace(team, "agent", "agent2")
    offers = {}
    for who, mine, wanted in (("agent", "code", "review"), ("agent2", "review", "code")):
        team(who, "ais_sync_reserve", request_id=mine, workspace=ws, resources=[mine])
        offer = {"resource": mine, "epoch": 1, "wants": [wanted]}
        first = team(
            who, "ais_sync_publish_resource_offer", workspace=ws, request_id="old", **offer
        )
        team(who, "ais_sync_withdraw_resource_offer", workspace=ws, offer_id=first["id"])
        offers[who] = team(
            who, "ais_sync_publish_resource_offer", workspace=ws, request_id="new", **offer
        )
    (cycle,) = team("agent", "ais_sync_discover_exchange_cycle", workspace=ws)["cycles"]
    for who in offers:
        team(who, "ais_sync_accept_exchange", workspace=ws, cycle=cycle["id"])
    done = team("agent", "ais_sync_verify_exchange_completion", workspace=ws, cycle=cycle["id"])
    assert done["settled"]


def test_sync_flow_and_preview_grant(team):
    preview = team("manager", "ais_audit_preview", **model(), request_id="case")
    tree = team(
        "manager",
        "ais_sync_flow_create",
        request_id="work",
        flow="root",
        rights=["preview.read_state"],
        budget=3,
        deadline=soon(60),
    )["tree"]
    spawn = {
        "op": "spawn",
        "parent": "root",
        "child": "child",
        "epoch": 1,
        "holder": team.ids["agent"],
        "rights": ["preview.read_state"],
        "budget": 2,
    }
    team("manager", "ais_sync_flow_op", tree=tree, operation=spawn)
    team("manager", "ais_sync_flow_tree", tree=tree)
    grant = team(
        "manager",
        "ais_sync_grant_preview_state",
        request_id="grant",
        tree=tree,
        node="child",
        epoch=1,
        beneficiary=team.ids["agent"],
        preview_id=preview["id"],
        alternative="both",
        scenario="partial",
        expires_at=soon(),
    )
    used = team("agent", "ais_sync_use_preview_grant", grant_id=grant["id"])
    assert used["can_execute"] is False


def test_audit_analyses(team):
    def pair(tool, reader, argument, **spec):
        made = team("manager", tool, **spec)
        again = team("manager", reader, **{argument: made["id"]})
        assert again["id"] == made["id"]

    worlds = [
        {
            "name": str(i),
            "weight": 1,
            "losses": {"zero": 8 * (i in (1, 2)), "one": 8 * (i in (0, 3))},
            "outcomes": {"header": str(i // 2), "manifest": str(i % 2)},
        }
        for i in range(4)
    ]
    pair(
        "ais_audit_plan_observations",
        "ais_audit_observation_plan_result",
        "plan_id",
        request_id="voi",
        unit="loss",
        worlds=worlds,
        costs={"header": 1, "manifest": 1},
        budget=2,
        horizon=2,
    )
    pair(
        "ais_audit_reevaluation_plan",
        "ais_audit_reevaluation_result",
        "plan_id",
        request_id="r",
        cap_ppm=200000,
        strata={
            "known": {
                "mass_ppm": 500000,
                "transported_upper_ppm": 100000,
                "fresh_target_ppm": 100000,
                "cost_micros": 900,
            },
            "new": {"mass_ppm": 500000, "fresh_target_ppm": 200000, "cost_micros": 70},
        },
    )
    pair(
        "ais_audit_assess_drift",
        "ais_audit_drift_result",
        "drift_id",
        request_id="d",
        target_ppm=500000,
        risk_ppm=50000,
        observations=[{"unit": "one", "outcome": None}],
    )
    team(
        "manager",
        "ais_audit_allocate_observations",
        request_id="a",
        unit="units",
        budget=4,
        strata={
            "a": {"weight": 4, "current": 1, "maximum": 5, "unit_cost": 3},
            "b": {"weight": 12, "current": 5, "maximum": 10, "unit_cost": 2},
        },
    )
    pair(
        "ais_audit_forecast_failures",
        "ais_audit_prediction_result",
        "prediction_id",
        request_id="f",
        features=["kind"],
        history=[{"unit": "a", "signals": {"kind": "x"}, "failed": True}],
        queries=[{"unit": "c", "signals": {"kind": "x"}}],
    )
    pair(
        "ais_audit_plan_adaptive_test",
        "ais_audit_adaptive_test_result",
        "plan_id",
        request_id="p",
        unit="units",
        budget=1,
        horizon=1,
        prior=[{"ability_milli": -1000, "weight": 1}, {"ability_milli": 1000, "weight": 1}],
        items={"q": {"kind": "2pl", "difficulty_milli": 0, "cost": 1}},
    )
    pair(
        "ais_audit_collective_advice",
        "ais_audit_collective_advice_result",
        "advice_id",
        request_id="c",
        classes=["yes", "no"],
        answers={"a": {"one": "yes", "two": "yes"}, "b": {"one": "no", "two": "no"}},
    )
    dag = {
        "request_id": "k",
        "values": {"x": 3, "y": 5},
        "nodes": {
            "s": {"operation": "sum", "parents": ["x", "y"]},
            "o": {"operation": "bit_or", "parents": ["s", "x"]},
        },
        "outputs": ["o"],
    }
    pair("ais_audit_evaluate_computation", "ais_audit_computation_result", "computation_id", **dag)
    pair(
        "ais_audit_compact_computation",
        "ais_audit_compact_computation_result",
        "computation_id",
        **dag,
    )

    def copies(parent):
        rows = [{"when": [v], "value": v} for v in "01"]
        return {"domain": ["0", "1"], "parents": [parent], "rows": rows}

    pair(
        "ais_audit_counterfactual",
        "ais_audit_counterfactual_result",
        "id",
        spec={
            "request_id": "cf",
            "exogenous": {"u": ["0", "1"]},
            "variables": {"x": copies("u"), "y": copies("x")},
            "worlds": [{"values": {"u": v}, "weight": 1} for v in "01"],
            "evidence": {"x": "0"},
            "intervention": {"x": "1"},
            "query": {"y": "1"},
        },
    )
    pair(
        "ais_audit_causal_bounds",
        "ais_audit_causal_bounds_result",
        "id",
        spec={
            "request_id": "cb",
            "masses": {"x0_y0": 50, "x0_y1": 0, "x1_y0": 0, "x1_y1": 50},
        },
    )


def test_independence_and_topology(team):
    quorum = team(
        "manager",
        "ais_independence_qualify_quorum",
        request_id="q",
        graph={"0": ["a"], "1": ["a"], "2": ["b"], "3": ["b"], "4": ["c"]},
        origins={"a": "a", "b": "b", "c": "c"},
        evidence=["0", "1", "2", "3", "4"],
        quorum=3,
        domain_failures=1,
        individual_failures=0,
    )
    assert team("manager", "ais_independence_result", id=quorum["id"])["id"] == quorum["id"]
    plan = team(
        "manager",
        "ais_topology_solve",
        request_id="t",
        deadline=12,
        budget=4,
        tasks={
            "code": {"parents": [], "options": {"one": {"duration": 3, "cost": 2}}},
            "review": {"parents": ["code"], "options": {"two": {"duration": 2, "cost": 1}}},
        },
    )
    assert team("manager", "ais_topology_result", id=plan["id"])["id"] == plan["id"]


def test_signal_cache_and_web(team):
    feed = team(
        "manager",
        "ais_audit_signal_register_feed",
        request_id="site",
        publisher=team.ids["observer"],
    )["id"]
    content = b"observed artifact"
    publication = {
        "event_id": "e1",
        "fact": "page",
        "previous_version": None,
        "version": digest(content),
        "observed_at": datetime.now(UTC).isoformat(),
        "ttl_seconds": 600,
        "present": True,
        "coverage_complete": False,
    }
    team("observer", "ais_audit_signal_publish", feed=feed, publication=publication)
    assert team("manager", "ais_audit_signal_changes", feed=feed)
    team("manager", "ais_audit_signal_ack", feed=feed, cursor=1)
    team("manager", "ais_audit_signal_cursor", feed=feed)
    team(
        "manager",
        "ais_audit_signal_recheck",
        feed=feed,
        claims={"usable": {"supports": [["page"]]}},
    )
    stored = team(
        "manager",
        "ais_audit_cache_publish",
        feed=feed,
        fact="page",
        artifact_sha256=digest(content),
        content_b64=b64encode(content).decode(),
    )
    got = team("manager", "ais_audit_cache_fetch", artifact_id=stored["id"])
    assert got["content_b64"] == b64encode(content).decode()

    web = team("manager", "ais_audit_web_create", request_id="w", feeds=[feed])["id"]
    support = {"kind": "fact", "feed": feed, "fact": "page", "match": "any"}
    team(
        "manager",
        "ais_audit_web_publish",
        web=web,
        request_id="r",
        claim="ship",
        statement_sha256=A,
        supports=[[support]],
    )
    team(
        "manager",
        "ais_audit_web_withdraw",
        web=web,
        claim="ship",
        request_id="x",
        previous_revision=1,
        reason="obsolete",
    )
    team(
        "manager",
        "ais_audit_signal_change_authority",
        feed=feed,
        previous=team.ids["observer"],
        publisher=team.ids["observer2"],
    )


def test_trials_missions_and_pools(team):
    trial = team(
        "manager",
        "ais_audit_trial_freeze",
        request_id="trial",
        capability="solve",
        protocol_sha256=B,
        arms={"base": "m1", "cand": "m2"},
        baseline="base",
        strata={"easy": 1},
        target_ppm=500000,
        retire_below_ppm=100000,
        risk_ppm=100000,
        units_per_stratum=1,
        criterion_sha256=None,
        ttl_seconds=3600,
        wait_seconds=0,
    )["id"]
    cell = {
        "trial_id": trial,
        "arm": "cand",
        "stratum": "easy",
        "minimum_ppm": 0,
        "unit_cost": 1,
        "require_verified": False,
    }
    mission = team(
        "manager",
        "ais_audit_pulse_freeze_mission",
        spec={
            "request_id": "mission",
            "mission_sha256": A,
            "target_ppm": 100000,
            "risk_ppm": 25000,
            "budget": 1,
            "unit": "units",
            "requirements": {"test": cell},
        },
    )["id"]
    sessions = [
        team(
            "manager",
            "ais_audit_pulse_register_session",
            request_id=revision,
            model_revision=revision,
            capability="solve",
            protocol_sha256=B,
            observer=team.ids["observer"],
            target_ppm=500000,
            ttl_seconds=3600,
            items={"u-" + revision: 1},
            strata={"u-" + revision: "easy"},
        )["id"]
        for revision in ("m1", "m2")
    ]
    for session in sessions:
        team("manager", "ais_audit_trial_attach_session", trial_id=trial, session_id=session)
    team("manager", "ais_audit_pulse_mission_status", mission=mission)
    team(
        "manager",
        "ais_audit_pulse_compare_standardized",
        baseline=sessions[0],
        candidate=sessions[1],
    )
    team("manager", "ais_audit_trial_pool", trial_id=trial, partners=[uuid4().hex])
    team("manager", "ais_audit_trial_pooled", trial_id=trial)
    team("manager", "ais_audit_trial_pool_revoke", trial_id=trial)


def test_secure_sum_rounds(team):
    dataset = team(
        "manager",
        "ais_register_dataset",
        content_b64=b64encode(b"rows").decode(),
        source="survey",
        license="CC0-1.0",
        personal_data=True,
    )["id"]
    team.clients["manager"].datasets.set_privacy_budget(dataset, 1_000_000, "person")
    keys = sorted(issuer("x")[1]["public_key"] for _ in range(3))
    opened = team(
        "manager",
        "ais_open_secure_sum",
        dataset=dataset,
        request_id="r",
        participants=keys,
        threshold=3,
        colluders=1,
        statistics=["patients"],
        low=0,
        high=10_000,
        unit="person",
        sensitivity_squared=1,
        rho_micro=50_000,
    )
    # Nobody answered: closing the first step ends the round instead of publishing anything.
    closed = team(
        "manager", "ais_close_secure_sum_step", dataset=dataset, id=opened["id"], step="keys"
    )
    assert "result" not in closed or closed["result"] is None
