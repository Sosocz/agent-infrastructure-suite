"""Synchronous clients for Agent Infrastructure Suite v1.

- ``Client``: product APIs with an API key (``X-API-Key``). One role per instance.
- ``AccountClient``: account plane with a user session (signup, organizations, API keys, usage).
"""

import os
import re
import ssl
from base64 import b64encode
from collections.abc import Callable
from hashlib import sha256
from typing import Any

import httpx

Data = dict[str, Any]


class APIError(Exception):
    """Server error without headers, submitted evidence or raw response body."""

    def __init__(self, status: int, code: str):
        self.status = status
        self.code = code
        super().__init__(f"AIS {status}: {code}")


def _identifier(value: str) -> str:
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", value):
        raise ValueError("Invalid resource ID")
    return value


def _http(url: str, headers: dict[str, str], timeout: float, transport) -> httpx.Client:
    base = httpx.URL(url)
    local = base.host in ("127.0.0.1", "localhost", "::1")
    if (
        not base.host
        or base.userinfo
        or base.query
        or base.fragment
        or not (base.scheme == "https" or (local and base.scheme == "http"))
    ):
        raise ValueError("Use HTTPS or a loopback HTTP endpoint")
    if any(not v.strip() or any(c.isspace() for c in v) for v in headers.values()):
        raise ValueError("Invalid credential format")
    # A private installation signs its own certificates: trust that authority, and only that one.
    authority = os.environ.get("AIS_CA_FILE")
    return httpx.Client(
        base_url=url.rstrip("/") + "/v1/",
        headers=headers,
        transport=transport,
        follow_redirects=False,
        trust_env=False,
        verify=ssl.create_default_context(cafile=authority) if authority else True,
        timeout=timeout,
    )


class Client:
    """One role per instance. Use a context manager or close explicitly.

    Mission products (Coverage, Contract, Economics) are methods of the client. The five other
    products are namespaces: ``failures``, ``datasets``, ``transfers``, ``experiments``,
    ``knowledge``.
    """

    def __init__(
        self,
        url: str,
        api_key: str,
        *,
        timeout: float = 15,
        transport: httpx.BaseTransport | None = None,
    ):
        try:
            self._http = _http(url, {"X-API-Key": api_key}, timeout, transport)
        except ValueError as exc:
            if "endpoint" in str(exc):
                raise
            raise ValueError("Invalid API key format") from exc
        self.failures = FailureBank(self)
        self.datasets = DatasetPassport(self)
        self.transfers = AgentTransfer(self)
        self.experiments = ExperimentVault(self)
        self.knowledge = KnowledgeExpiration(self)
        self.verify = Assurance(self, "verify")
        self.audit_campaign = Assurance(self, "audit")
        self.pulse = Pulse(self)
        self.signal = Signal(self)
        self.web = ConclusionWeb(self)
        self.autonomy = Autonomy(self)
        self.federation = Federation(self)

    def recheck(self, spec: Data) -> Data:
        return self._call("POST", "audit/recheck", spec)

    def runtime_observe(self, job: str, fact: Data) -> Data:
        return self._call("POST", "verify/runtime/" + _identifier(job) + "/observe", fact)

    def runtime_status(self, job: str, item: str) -> Data:
        return self._call("GET", "verify/runtime/" + _identifier(job) + "/status", None, item=item)

    def analyze_independence(self, spec: Data) -> Data:
        return self._call("POST", "independence/analyze", spec)

    def qualify_quorum(self, spec: Data) -> Data:
        return self._call("POST", "independence/quorum", spec)

    def plan_observations(self, spec: Data) -> Data:
        return self._call("POST", "audit/observation-plan", spec)

    def preview(self, spec: Data) -> Data:
        """Simulate declared changes and retain an Audit receipt, without executing them."""
        return self._call("POST", "audit/preview", spec)

    def preview_result(self, id: str) -> Data:
        return self._call("GET", "audit/preview/" + _identifier(id))

    def submit_resource_inventory(self, spec: Data) -> Data:
        return self._call("POST", "sync/lifecycle/inventories", spec)

    def inspect_resource_inventory(self, spec: Data) -> Data:
        return self._call("POST", "sync/lifecycle/inspect-inventory", spec)

    def inspect_resource_lifecycle(self, spec: Data) -> Data:
        return self._call("POST", "sync/lifecycle", spec)

    def set_attention_policy(self, spec: Data) -> Data:
        return self._call("POST", "sync/attention/policy", spec)

    def create_flow_tree(self, spec: Data) -> Data:
        return self._call("POST", "sync/flows", spec)

    def flow_operation(self, tree: str, operation: Data) -> Data:
        return self._call("POST", "sync/flows/" + _identifier(tree) + "/ops", operation)

    def publish_resource_offer(self, workspace: str, spec: Data) -> Data:
        return self._call("POST", "sync/exchanges/" + _identifier(workspace) + "/offers", spec)

    def withdraw_resource_offer(self, workspace: str, offer_id: str) -> Data:
        return self._call(
            "POST",
            "sync/exchanges/"
            + _identifier(workspace)
            + "/offers/"
            + _identifier(offer_id)
            + "/withdraw",
        )

    def discover_exchange_cycle(self, workspace: str) -> Data:
        return self._call("GET", "sync/exchanges/" + _identifier(workspace))

    def accept_exchange(self, workspace: str, cycle: str) -> Data:
        return self._call(
            "POST",
            "sync/exchanges/" + _identifier(workspace) + "/" + _identifier(cycle) + "/accept",
        )

    def verify_exchange_completion(self, workspace: str, cycle: str) -> Data:
        return self._call(
            "GET", "sync/exchanges/" + _identifier(workspace) + "/" + _identifier(cycle)
        )

    def grant_preview_state(self, spec: Data) -> Data:
        return self._call("POST", "sync/preview-grants", spec)

    def use_preview_grant(self, grant_id: str) -> Data:
        return self._call("POST", "sync/preview-grants/" + _identifier(grant_id) + "/use")

    def revoke_preview_grant(self, grant_id: str) -> Data:
        return self._call("POST", "sync/preview-grants/" + _identifier(grant_id) + "/withdraw")

    def flow_tree(self, tree: str) -> Data:
        return self._call("GET", "sync/flows/" + _identifier(tree))

    def request_attention(self, spec: Data) -> Data:
        return self._call("POST", "sync/attention", spec)

    def escalate_preview(self, spec: Data) -> Data:
        return self._call("POST", "sync/attention/from-preview", spec)

    def drain_attention(self, workspace: str) -> Data:
        return self._call("POST", "sync/attention/drain", {"workspace": workspace})

    def resolve_agent(self, workspace: str, name: str) -> Data:
        return self._call("GET", "sync/" + _identifier(workspace) + "/resolve/" + _identifier(name))

    def find_agent(self, name: str) -> Data:
        """Live agents with this name in every workspace you belong to. Rename: sync("set_agent_names")."""
        return self._call("GET", "sync/directory/agents/" + _identifier(name))

    def find_capability(
        self,
        capability: str,
        *,
        version: str | None = None,
        protocol: str | None = None,
        min_units: int | None = None,
        max_unit_cost_micros: int | None = None,
    ) -> Data:
        """``resolve_capability`` over every workspace you belong to."""
        return self._call(
            "GET",
            "sync/directory/capabilities/" + _identifier(capability),
            version=version,
            protocol=protocol,
            min_units=min_units,
            max_unit_cost_micros=max_unit_cost_micros,
        )

    def register_capability(self, workspace: str, spec: Data) -> Data:
        return self._call("POST", "sync/" + _identifier(workspace) + "/capabilities", spec)

    def resolve_capability(
        self,
        workspace: str,
        capability: str,
        *,
        version: str | None = None,
        protocol: str | None = None,
        min_units: int | None = None,
        max_unit_cost_micros: int | None = None,
    ) -> Data:
        return self._call(
            "GET",
            "sync/" + _identifier(workspace) + "/capabilities/" + _identifier(capability),
            version=version,
            protocol=protocol,
            min_units=min_units,
            max_unit_cost_micros=max_unit_cost_micros,
        )

    def reservation_flow(self, workspace: str, resources: list[str]) -> Data:
        return self._call(
            "POST", "sync/" + _identifier(workspace) + "/reservation-flow", {"resources": resources}
        )

    def allocate_observations(self, spec: Data) -> Data:
        return self._call("POST", "audit/allocation", spec)

    def allocation_result(self, id: str) -> Data:
        return self._call("GET", "audit/allocation/" + _identifier(id))

    def forecast_failures(self, spec: Data) -> Data:
        return self._call("POST", "audit/prediction", spec)

    def prediction_result(self, id: str) -> Data:
        return self._call("GET", "audit/prediction/" + _identifier(id))

    def plan_adaptive_test(self, spec: Data) -> Data:
        return self._call("POST", "audit/adaptive-test", spec)

    def adaptive_test_result(self, id: str) -> Data:
        return self._call("GET", "audit/adaptive-test/" + _identifier(id))

    def collective_advice(self, spec: Data) -> Data:
        return self._call("POST", "audit/collective-advice", spec)

    def collective_advice_result(self, id: str) -> Data:
        return self._call("GET", "audit/collective-advice/" + _identifier(id))

    def counterfactual(self, spec: Data) -> Data:
        """Query a declared structural causal model. The answer is as good as the model."""
        return self._call("POST", "audit/counterfactual", spec)

    def counterfactual_result(self, id: str) -> Data:
        return self._call("GET", "audit/counterfactual/" + _identifier(id))

    def causal_bounds(self, spec: Data) -> Data:
        return self._call("POST", "audit/causal-bounds", spec)

    def causal_bounds_result(self, id: str) -> Data:
        return self._call("GET", "audit/causal-bounds/" + _identifier(id))

    def assess_drift(self, spec: Data) -> Data:
        return self._call("POST", "audit/drift", spec)

    def drift_result(self, id: str) -> Data:
        return self._call("GET", "audit/drift/" + _identifier(id))

    def request_observation(self, spec: Data) -> Data:
        """Journal a measurement request as a Sync task; results stay unverified until reviewed."""
        return self._call("POST", "sync/observations", spec)

    def collect_observation(self, id: str, reading: Data) -> Data:
        return self._call("POST", "sync/observations/" + _identifier(id) + "/collect", reading)

    def validate_observation(self, id: str, reading: Data) -> Data:
        return self._call("POST", "sync/observations/" + _identifier(id) + "/validate", reading)

    def observation_status(self, id: str) -> Data:
        return self._call("GET", "sync/observations/" + _identifier(id))

    def compact_computation(self, spec: Data) -> Data:
        return self._call("POST", "audit/compact-computation", spec)

    def compact_computation_result(self, id: str) -> Data:
        return self._call("GET", "audit/compact-computation/" + _identifier(id))

    def evaluate_computation(self, spec: Data) -> Data:
        return self._call("POST", "audit/computation", spec)

    def computation_result(self, id: str) -> Data:
        return self._call("GET", "audit/computation/" + _identifier(id))

    def publish_cached_artifact(self, spec: Data) -> Data:
        return self._call("POST", "audit/cache", spec)

    def check_cached_artifacts(self, items: list[Data]) -> Data:
        """Validate local byte digests against live Signal observations as one batch."""
        return self._call("POST", "audit/cache/check", {"items": items})

    def cached_artifact(self, id: str) -> Data:
        return self._call("GET", "audit/cache/" + _identifier(id))

    def observation_plan_result(self, id: str) -> Data:
        return self._call("GET", "audit/observation-plan/" + _identifier(id))

    def independence_result(self, id: str) -> Data:
        return self._call("GET", "independence/" + _identifier(id))

    def solve_topology(self, spec: Data) -> Data:
        return self._call("POST", "topology/solve", spec)

    def fixed_risk(self, spec: Data) -> Data:
        return self._call("POST", "topology/fixed-risk", spec)

    def topology_result(self, id: str) -> Data:
        return self._call("GET", "topology/" + _identifier(id))

    def capabilities(self) -> Data:
        return self._call("GET", "capabilities")

    def sync(self, op: str, *, request_id: str, **fields) -> Data:
        """Keep request_id and the complete payload unchanged when recovering a lost response."""
        return self._call("POST", "sync", dict(fields, op=op, request_id=request_id))

    def sync_release(self, workspace: str, *, request_id: str, epochs: dict[str, int]) -> Data:
        """Pass the original reserve receipt's resource to epoch mapping."""
        return self.sync(
            "release",
            workspace=workspace,
            request_id=request_id,
            resources=sorted(epochs),
            epochs=epochs,
        )

    def sync_task_status(self, workspace: str, task: str) -> Data:
        return self._call("GET", f"sync/{_identifier(workspace)}/tasks/{_identifier(task)}")

    def sync_read_messages(self, workspace: str, after: int = 0) -> Data:
        return self._call("GET", f"sync/{_identifier(workspace)}/messages", after=after)

    def sync_inbox(self, workspace: str, *, wait: int | None = None) -> Data:
        """Unread messages after the server-side cursor. Acknowledge with sync("ack", seq=...).

        ``wait`` (seconds, at most 10): an empty inbox waits for a message instead of answering at once.
        """
        return self._call("GET", f"sync/{_identifier(workspace)}/inbox", wait=wait)

    def sync_members(self, workspace: str) -> Data:
        """Stated presence and last observed activity of every member."""
        return self._call("GET", f"sync/{_identifier(workspace)}/members")

    def sync_tasks(self, workspace: str) -> Data:
        return self._call("GET", f"sync/{_identifier(workspace)}/tasks")

    def sync_reservations(self, workspace: str) -> Data:
        return self._call("GET", f"sync/{_identifier(workspace)}/reservations")

    def __enter__(self):
        return self

    def close(self):
        self._http.close()

    def __exit__(self, *_):
        self.close()

    def _call(self, method: str, path: str, body: Data | bytes | None = None, /, **query) -> Any:
        params = {k: v for k, v in query.items() if v is not None}
        if isinstance(body, bytes):
            response = self._http.request(
                method,
                path,
                content=body,
                params=params,
                headers={"Content-Type": "application/octet-stream"},
            )
        else:
            response = self._http.request(method, path, json=body, params=params)
        if not response.is_success:
            code = "request_failed"
            try:
                payload = response.json()
                detail = payload.get("detail") if isinstance(payload, dict) else None
                if isinstance(detail, str) and re.fullmatch("[a-z_]{1,64}", detail):
                    code = detail
            except ValueError:
                pass
            raise APIError(response.status_code, code)
        return response.json()

    def create_mission(self, job: Data, contract: Data) -> Data:
        """Create a job and its contract atomically. An empty contract uses exhaustive coverage."""
        return self._call("POST", "contracts/missions", {"job": job, "contract": contract})

    def create_job(
        self,
        items: dict[str, int],
        name: str = "Mission",
        *,
        critical: list[str] | None = None,
        scope: dict[str, str] | None = None,
        expected_sources: list[str] | None = None,
    ) -> Data:
        payload: Data = {
            "name": name,
            "items": items,
            "critical": [] if critical is None else critical,
        }
        if scope is not None:
            payload["scope"] = scope
        if expected_sources is not None:
            payload["expected_sources"] = expected_sources
        return self._call("POST", "jobs", payload)

    def inspection_plan(
        self, job: str, prices: dict[str, int], *, available_micros: int | None = None
    ) -> Data:
        return self._call(
            "POST",
            f"jobs/{_identifier(job)}/inspection-plan",
            {"prices": prices, "available_micros": available_micros},
        )

    def certificate(self, job: str) -> Data:
        return self._call("GET", f"jobs/{_identifier(job)}/certificate")

    def export_certificate(self, job: str) -> Data:
        return self._call("POST", f"jobs/{_identifier(job)}/certificate/export")

    def verify_certificate(self, job: str, certificate: Data) -> Data:
        return self._call("POST", f"jobs/{_identifier(job)}/certificate/verify", certificate)

    def revoke_certificate(self, job: str, reason: str) -> Data:
        return self._call("POST", f"jobs/{_identifier(job)}/revoke-certificate", {"reason": reason})

    def list_jobs(self, limit: int = 50, offset: int = 0) -> list[Data]:
        return self._call("GET", "jobs", limit=limit, offset=offset)

    def record(self, event: Data) -> Data:
        """For a retry, pass exactly the same event, including its event_id."""
        return self._call("POST", "events", event)

    def close_job(self, job: str) -> Data:
        return self._call("POST", f"jobs/{_identifier(job)}/close")

    def replay(self, job: str) -> Data:
        return self._call("GET", f"jobs/{_identifier(job)}/replay")

    def coverage(self, job: str) -> Data:
        return self._call("GET", f"coverage/jobs/{_identifier(job)}")

    def missing(self, job: str) -> Data:
        return self._call("GET", f"coverage/jobs/{_identifier(job)}/missing")

    def discrepancies(self, job: str) -> Data:
        return self._call("GET", f"coverage/jobs/{_identifier(job)}/discrepancies")

    def create_contract(self, job: str, **rules) -> Data:
        return self._call("POST", "contracts", {**rules, "job_id": job})

    def validate(self, job: str) -> Data:
        return self._call("POST", f"contracts/{_identifier(job)}/validate")

    def report(self, job: str) -> Data:
        return self._call("GET", f"contracts/{_identifier(job)}/report")

    def violations(self, job: str) -> Data:
        return self._call("GET", f"contracts/{_identifier(job)}/violations")

    def budget(self, job: str, limit_micros: int) -> Data:
        return self._call(
            "POST", "economics/budgets", {"job_id": job, "limit_micros": limit_micros}
        )

    def costs(self, job: str) -> Data:
        return self._call("GET", f"economics/jobs/{_identifier(job)}")

    def compare(self) -> Data:
        return self._call("GET", "economics/compare")

    def forecast(self, jobs: int = 1) -> Data:
        return self._call("GET", "economics/forecast", jobs=jobs)

    # R15 statistical certification. The risk policy is part of the contract and fixed before
    # the mission starts: create_contract(job, minimum_coverage="0.95",
    #     certification={"mode": "statistical", "risk_limit": "0.05"}).
    def start_audit(self, job: str) -> Data:
        """Freeze the mission and draw the audit order. Agent events are refused afterwards."""
        return self._call("POST", f"contracts/{_identifier(job)}/audit/start")

    def audit(self, job: str, *, next: int = 20, unit_cost_micros: int | None = None) -> Data:
        """Audit state, next items to check in order and, with a unit cost, the check plan."""
        return self._call(
            "GET",
            f"contracts/{_identifier(job)}/audit",
            next=next,
            unit_cost_micros=unit_cost_micros,
        )


def _b64(content: bytes) -> str:
    return b64encode(content).decode("ascii")


class Signal:
    """Versioned fact feed with a persistent per-key cursor, evaluated by Recheck."""

    def __init__(self, client: Client):
        self._client = client

    def register_feed(self, spec: Data) -> Data:
        return self._client._call("POST", "audit/signal/feeds", spec)

    def publish(self, feed: str, publication: Data) -> Data:
        return self._client._call(
            "POST", "audit/signal/" + _identifier(feed) + "/observe", publication
        )

    def change_authority(self, feed: str, previous: str, publisher: str) -> Data:
        return self._client._call(
            "POST",
            "audit/signal/" + _identifier(feed) + "/authority",
            {"previous": previous, "publisher": publisher},
        )

    def changes(
        self,
        feed: str,
        *,
        after: int | None = None,
        limit: int | None = None,
        wait: int | None = None,
    ) -> Data:
        """``wait`` (seconds, at most 10): an empty page waits for a publication."""
        return self._client._call(
            "GET",
            "audit/signal/" + _identifier(feed) + "/changes",
            after=after,
            limit=limit,
            wait=wait,
        )

    def ack(self, feed: str, cursor: int) -> Data:
        return self._client._call(
            "POST", "audit/signal/" + _identifier(feed) + "/ack", {"cursor": cursor}
        )

    def cursor(self, feed: str) -> Data:
        return self._client._call("GET", "audit/signal/" + _identifier(feed) + "/cursor")

    def recheck(self, feed: str, claims: Data, *, at_seq: int | None = None) -> Data:
        body: Data = {"claims": claims}
        if at_seq is not None:
            body["at_seq"] = at_seq
        return self._client._call("POST", "audit/signal/" + _identifier(feed) + "/recheck", body)


class Federation:
    """One node's verified knowledge logs. ``ais_client.federation`` signs and exchanges them."""

    def __init__(self, client):
        self._client = client

    def trust(self, spec: Data) -> Data:
        """Trust an issuer for named subject prefixes, on this node only."""
        return self._client._call("POST", "knowledge/federation/issuers", spec)

    def set_state(self, issuer: str, state: str) -> Data:
        return self._client._call(
            "POST", "knowledge/federation/issuers/state", {"issuer": issuer, "state": state}
        )

    def heads(self) -> Data:
        return self._client._call("GET", "knowledge/federation/heads")

    def entries(self, issuer: str, *, after: int = 0, limit: int = 100) -> Data:
        return self._client._call(
            "GET", "knowledge/federation/entries", issuer=issuer, after=after, limit=limit
        )

    def append(self, entries: list[Data]) -> Data:
        """Import verified entries, one's own or a peer's: the checks are the same."""
        return self._client._call("POST", "knowledge/federation/entries", {"entries": entries})

    def resolve(self, subject: str) -> Data:
        return self._client._call("GET", "knowledge/federation/resolve", subject=subject)


class ConclusionWeb:
    """Durable, revisable conclusions over Signal facts, with correction notices."""

    def __init__(self, client: Client):
        self._client = client

    def create(self, request_id: str, feeds: list[str]) -> Data:
        return self._client._call("POST", "audit/web", {"request_id": request_id, "feeds": feeds})

    def publish(self, web: str, conclusion: Data) -> Data:
        """Publish or revise one's own branch. A revision names the previous one."""
        return self._client._call(
            "POST", "audit/web/" + _identifier(web) + "/conclusions", conclusion
        )

    def withdraw(self, web: str, withdrawal: Data) -> Data:
        return self._client._call("POST", "audit/web/" + _identifier(web) + "/withdraw", withdrawal)

    def refresh(self, web: str) -> Data:
        """Apply source corrections, authority changes and expirations."""
        return self._client._call("POST", "audit/web/" + _identifier(web) + "/refresh")

    def read(self, web: str, claim: str) -> Data:
        """Act on a verdict only when ``current`` is true."""
        return self._client._call(
            "GET", "audit/web/" + _identifier(web) + "/conclusions", claim=claim
        )

    def history(self, web: str, claim: str, *, after: int = 0) -> Data:
        return self._client._call(
            "GET", "audit/web/" + _identifier(web) + "/history", claim=claim, after=after
        )

    def notices(self, web: str, *, after: int | None = None, limit: int | None = None) -> Data:
        return self._client._call(
            "GET", "audit/web/" + _identifier(web) + "/notices", after=after, limit=limit
        )

    def ack(self, web: str, cursor: int) -> Data:
        return self._client._call(
            "POST", "audit/web/" + _identifier(web) + "/ack", {"cursor": cursor}
        )

    def agenda(self, web: str, budget: int) -> Data:
        return self._client._call("GET", "audit/web/" + _identifier(web) + "/agenda", budget=budget)


class Autonomy:
    """Graduated autonomy: permits, approvals and observed outcomes for one ladder."""

    def __init__(self, client: Client):
        self._client = client

    def create(self, policy: Data) -> Data:
        return self._client._call("POST", "audit/autonomy", policy)

    def status(self, id: str) -> Data:
        return self._client._call("GET", "audit/autonomy/" + _identifier(id))

    def request_permit(self, id: str, request: Data) -> Data:
        """Never show ``audited`` to the agent: the draw must not influence its action."""
        return self._client._call("POST", "audit/autonomy/" + _identifier(id) + "/permits", request)

    def permits(self, id: str, *, state: str | None = None, limit: int = 50) -> Data:
        return self._client._call(
            "GET", "audit/autonomy/" + _identifier(id) + "/permits", state=state, limit=limit
        )

    def _permit(self, id, permit, action):
        return "audit/autonomy/" + _identifier(id) + "/permits/" + _identifier(permit) + action

    def approve(self, id: str, permit: str) -> Data:
        return self._client._call("POST", self._permit(id, permit, "/approve"))

    def redeem(self, id: str, permit: str, action_sha256: str) -> Data:
        """Consume a permit once, immediately before the effect."""
        return self._client._call(
            "POST", self._permit(id, permit, "/redeem"), {"action_sha256": action_sha256}
        )

    def execute[T](self, id: str, permit: str, action: bytes, effect: Callable[[bytes], T]) -> T:
        """Redeem for these exact bytes before calling the local effect once."""
        if not isinstance(action, bytes) or not callable(effect):
            raise TypeError("expected action bytes and a callable effect")
        payload = bytes(action)
        digest = sha256(payload).hexdigest()
        receipt = self.redeem(id, permit, digest)
        if (receipt.get("id"), receipt.get("state"), receipt.get("action_sha256")) != (
            permit,
            "redeemed",
            digest,
        ):
            raise ValueError("invalid redemption receipt")
        return effect(payload)

    def observe(self, id: str, outcome: Data) -> Data:
        return self._client._call("POST", "audit/autonomy/" + _identifier(id) + "/observe", outcome)

    def reset(self, id: str, model_revision: str, reason: str) -> Data:
        return self._client._call(
            "POST",
            "audit/autonomy/" + _identifier(id) + "/reset",
            {"model_revision": model_revision, "reason": reason},
        )


class Pulse:
    """Finite cohort measurements under Audit grants."""

    def __init__(self, client: Client):
        self._client = client

    def register_session(self, spec: Data) -> Data:
        return self._client._call("POST", "audit/pulse/sessions", spec)

    def record_verified_outcome(self, session_id: str, event: Data) -> Data:
        return self._client._call(
            "POST", "audit/pulse/" + _identifier(session_id) + "/observe", event
        )

    def freeze_mission(self, spec: Data) -> Data:
        """Freeze the trial cells a mission requires, before their sessions attach."""
        return self._client._call("POST", "audit/pulse/missions", spec)

    def mission_status(self, mission: str) -> Data:
        return self._client._call("GET", "audit/pulse/missions/" + _identifier(mission))

    def freeze_trial(self, spec: Data) -> Data:
        """Freeze a prospective protocol before any cohort exists."""
        return self._client._call("POST", "audit/pulse/trials", spec)

    def attach_trial_session(self, trial_id: str, session_id: str) -> Data:
        """Add a sealed Pulse session, registered after the freeze and without evidence."""
        return self._client._call(
            "POST",
            "audit/pulse/trials/" + _identifier(trial_id) + "/sessions",
            {"session_id": session_id},
        )

    def trial_monitor(self, trial_id: str, arm: str, stratum: str) -> Data:
        """Anytime bounds and drift alarm on a frozen trial cell."""
        return self._client._call(
            "GET",
            "audit/pulse/trials/" + _identifier(trial_id) + "/monitor",
            arm=arm,
            stratum=stratum,
        )

    def trial_evaluation(self, trial_id: str, *, as_of_us: int | None = None) -> Data:
        """Fixed-design bounds and an advisory decision; never switches a model."""
        return self._client._call(
            "GET",
            "audit/pulse/trials/" + _identifier(trial_id) + "/evaluation",
            as_of_us=as_of_us,
        )

    def pool_trial(self, trial_id: str, *, partners: list[str], min_contributors: int = 3) -> Data:
        """Consent to pool this trial's counts with named organizations (mutual, revocable)."""
        return self._client._call(
            "POST",
            "audit/pulse/trials/" + _identifier(trial_id) + "/pool",
            {"partners": partners, "min_contributors": min_contributors},
        )

    def revoke_trial_pool(self, trial_id: str) -> Data:
        return self._client._call(
            "POST", "audit/pulse/trials/" + _identifier(trial_id) + "/pool/revoke"
        )

    def pooled_trial(self, trial_id: str) -> Data:
        return self._client._call("GET", "audit/pulse/trials/" + _identifier(trial_id) + "/pool")

    def capability_status(self, session_id: str, *, as_of_us: int | None = None) -> Data:
        return self._client._call(
            "GET", "audit/pulse/" + _identifier(session_id) + "/status", as_of_us=as_of_us
        )

    def capability_history(self, session_id: str, *, after: int = 0) -> Data:
        return self._client._call(
            "GET", "audit/pulse/" + _identifier(session_id) + "/history", after=after
        )

    def compare_sessions(self, baseline: str, candidate: str) -> Data:
        path = "audit/pulse/" + _identifier(baseline) + "/compare/" + _identifier(candidate)
        return self._client._call("GET", path)

    def compare_standardized(self, baseline: str, candidate: str) -> Data:
        path = "audit/pulse/" + _identifier(baseline) + "/standardized/" + _identifier(candidate)
        return self._client._call("GET", path)


class Assurance:
    """One named observer, fixed scope and a sealed decision."""

    def __init__(self, client: Client, product: str):
        if product not in ("verify", "audit"):
            raise ValueError("Invalid capability")
        self._client = client
        self._root = product + "/"

    def prepare(self, spec: Data) -> Data:
        return self._client._call("POST", self._root + "prepare", spec)

    def start(self, job: str) -> Data:
        if self._root != "audit/":
            raise ValueError("Only statistical audits draw a sample")
        return self._client._call("POST", self._root + _identifier(job) + "/start")

    def reevaluation_plan(self, spec: Data) -> Data:
        """Audit only. Conditional inspection targets, never a certification."""
        if self._root != "audit/":
            raise ValueError("Only Audit plans statistical reevaluations")
        return self._client._call("POST", "audit/reevaluation-plan", spec)

    def reevaluation_result(self, plan: str) -> Data:
        if self._root != "audit/":
            raise ValueError("Only Audit plans statistical reevaluations")
        return self._client._call("GET", "audit/reevaluation-plan/" + _identifier(plan))

    def observe(self, event: Data) -> Data:
        return self._client._call("POST", self._root + "observe", event)

    def status(self, job: str) -> Data:
        return self._client._call("GET", self._root + _identifier(job) + "/status")

    def finalize(self, job: str) -> Data:
        return self._client._call("POST", self._root + _identifier(job) + "/finalize")

    def certificate(self, job: str) -> Data:
        return self._client._call("POST", self._root + _identifier(job) + "/certificate")

    def check(self, job: str, certificate: Data) -> Data:
        return self._client._call("POST", self._root + _identifier(job) + "/check", certificate)

    def revoke(self, job: str, reason: str) -> Data:
        return self._client._call(
            "POST", self._root + _identifier(job) + "/revoke", {"reason": reason}
        )


class _Product:
    path = ""

    def __init__(self, client: Client):
        self._client = client

    def _call(self, method: str, path: str = "", body: Data | None = None, /, **query) -> Any:
        return self._client._call(method, self.path + path, body, **query)

    def list(self, limit: int = 50, offset: int = 0) -> Data:
        """Newest first: {"items": [...], "limit", "offset", "has_more"}."""
        return self._call("GET", limit=limit, offset=offset)


class FailureBank(_Product):
    path = "failures"

    def record(self, *, task: str, environment: str, model: str, method: str, cause: str) -> Data:
        spec = {"task": task, "environment": environment, "model": model}
        return self._call("POST", "", spec | {"method": method, "cause": cause})

    def resolve(self, failure: str, *, method: str, sha256: str) -> Data:
        """Observer key only: attests the resolution artifact digest."""
        return self._call(
            "POST", f"/{_identifier(failure)}/resolution", {"method": method, "sha256": sha256}
        )

    def search(
        self, query: str, *, environment: str, method: str | None = None, limit: int = 10
    ) -> list[Data]:
        spec = {"query": query, "environment": environment, "method": method, "limit": limit}
        return self._call("POST", "/search", spec)

    def statistics(
        self,
        *,
        environment: str | None = None,
        method: str | None = None,
        successes: int | None = None,
    ) -> Data:
        return self._call(
            "GET", "/statistics", environment=environment, method=method, successes=successes
        )

    def set_compatibility(self, method: str, keys: list[str]) -> Data:
        return self._call("POST", "/compatibility", {"method": method, "keys": keys})

    def observe_attempt(self, cohort: Data, attempt_id: str, failed: bool) -> Data:
        """Observer key only. Same attempt_id twice with the same body is idempotent."""
        return self._call(
            "POST", "/attempts", {"cohort": cohort, "attempt_id": attempt_id, "failed": failed}
        )

    def cohort(self, cohort: str) -> Data:
        return self._call("GET", f"/cohorts/{_identifier(cohort)}")


class DatasetPassport(_Product):
    path = "datasets"

    def register(
        self, content: bytes, *, source: str, license: str, personal_data: bool | str
    ) -> Data:
        spec = {"content_b64": _b64(content), "source": source, "license": license}
        return self._call("POST", "/register", spec | {"personal_data": personal_data})

    def add_version(self, dataset: str, content: bytes, *, transformation: str) -> Data:
        spec = {"content_b64": _b64(content), "transformation": transformation}
        return self._call("POST", f"/{_identifier(dataset)}/versions", spec)

    def verify(self, dataset: str, content: bytes, *, version: int | None = None) -> Data:
        spec = {"content_b64": _b64(content), "version": version}
        return self._call("POST", f"/{_identifier(dataset)}/verify", spec)

    def fingerprint_stream(self, content: bytes, *, index: int | None = None) -> Data:
        """Send raw bytes and optionally request a Merkle inclusion path for one block."""
        if not isinstance(content, bytes):
            raise TypeError("expected bytes")
        return self._client._call("POST", self.path + "/fingerprint-stream", content, index=index)

    def verify_block(
        self,
        dataset: str,
        content: bytes,
        *,
        index: int,
        path: list[str],
        version: int | None = None,
    ) -> Data:
        spec = {"content_b64": _b64(content), "version": version, "index": index, "path": path}
        return self._call("POST", f"/{_identifier(dataset)}/verify-block", spec)

    def lineage(self, dataset: str) -> list[Data]:
        return self._call("GET", f"/{_identifier(dataset)}/lineage")

    def passport(self, dataset: str) -> Data:
        return self._call("GET", f"/{_identifier(dataset)}/passport")

    def set_privacy_budget(self, dataset: str, rho_micro: int, unit: str) -> Data:
        """Open the zCDP budget of a dataset. Later calls can only lower it."""
        return self._client._call(
            "POST",
            f"datasets/{_identifier(dataset)}/privacy",
            {"rho_micro": rho_micro, "unit": unit},
        )

    def privacy_budget(self, dataset: str) -> Data:
        return self._client._call("GET", f"datasets/{_identifier(dataset)}/privacy")

    def release_statistics(self, dataset: str, spec: Data) -> Data:
        """Publish integer statistics with exact discrete Gaussian noise, charged to the budget."""
        return self._client._call("POST", f"datasets/{_identifier(dataset)}/privacy/releases", spec)


class AgentTransfer(_Product):
    path = "transfers"

    def validate(self, manifest: Data) -> Data:
        return self._call("POST", "/validate", manifest)

    def export(self, manifest: Data) -> Data:
        return self._call("POST", "/export", manifest)

    def import_(self, manifest: Data, contents: dict[str, bytes] | None = None) -> Data:
        body = dict(manifest)
        if contents is not None:
            body["content_b64"] = {k: _b64(v) for k, v in contents.items()}
        return self._call("POST", "/import", body)

    def get(self, transfer: str) -> Data:
        return self._call("GET", f"/{_identifier(transfer)}")

    def revalidate(
        self,
        transfer: str,
        *,
        current: Data,
        authorized: list[str],
        external: list[str] | None = None,
        contents: dict[str, bytes] | None = None,
    ) -> Data:
        spec = {
            "current": current,
            "authorized": authorized,
            "external": external or [],
            "content_b64": {k: _b64(v) for k, v in (contents or {}).items()},
        }
        return self._call("POST", f"/{_identifier(transfer)}/revalidate", spec)


class ExperimentVault(_Product):
    path = "experiments"

    def create(self, spec: Data) -> Data:
        return self._call("POST", "", spec)

    def add_artifact(self, experiment: str, *, name: str, sha256: str) -> Data:
        return self._call(
            "POST", f"/{_identifier(experiment)}/artifacts", {"name": name, "sha256": sha256}
        )

    def add_metrics(
        self, experiment: str, *, series: str, values: list[int | float | str], **extra
    ) -> Data:
        spec = {"series": series, "values": values, **extra}
        return self._call("POST", f"/{_identifier(experiment)}/metrics", spec)

    def manifest(self, experiment: str) -> Data:
        return self._call("GET", f"/{_identifier(experiment)}/manifest")

    def compare(self, experiment: str) -> Data:
        return self._call("GET", f"/{_identifier(experiment)}/compare")


class KnowledgeExpiration(_Product):
    path = "knowledge"

    def create(self, *, source: str, version: str, ttl_seconds: int, **extra) -> Data:
        spec = {"source": source, "version": version, "ttl_seconds": ttl_seconds, **extra}
        return self._call("POST", "", spec)

    def status(self, knowledge: str, *, source_version: str | None = None) -> Data:
        return self._call("GET", f"/{_identifier(knowledge)}/status", source_version=source_version)

    def refresh(self, knowledge: str, *, version: str, **interval) -> Data:
        return self._call(
            "POST", f"/{_identifier(knowledge)}/refresh", {"version": version, **interval}
        )

    def invalidate(self, knowledge: str, **interval) -> Data:
        return self._call("POST", f"/{_identifier(knowledge)}/invalidate", interval or None)

    def history(self, knowledge: str) -> list[Data]:
        return self._call("GET", f"/{_identifier(knowledge)}/history")

    def expired(self) -> list[Data]:
        return self._call("GET", "/expired")

    def register_source_description(self, spec: Data) -> Data:
        """Describe a pinned source version: capabilities, media type, declared license."""
        return self._call("POST", "/catalog", spec)

    def discover_sources(
        self, *, capability: str | None = None, limit: int = 50, offset: int = 0
    ) -> Data:
        """Sources with their current validity, never their bytes."""
        return self._call("GET", "/catalog", capability=capability, limit=limit, offset=offset)

    def as_of(
        self,
        knowledge: str,
        *,
        as_known_at: str,
        valid_at: str,
        source_version: str | None = None,
    ) -> Data:
        return self._call(
            "GET",
            f"/{_identifier(knowledge)}/as-of",
            as_known_at=as_known_at,
            valid_at=valid_at,
            source_version=source_version,
        )


class AccountClient:
    """Account plane for humans: signup, login, organizations, members, API keys and usage.

    The session token stays in memory. Prefer the developer portal for interactive use.
    """

    def __init__(
        self,
        url: str,
        session_token: str | None = None,
        *,
        timeout: float = 15,
        transport: httpx.BaseTransport | None = None,
    ):
        self._args = (url, timeout, transport)
        self._http = _http(url, {}, timeout, transport)
        if session_token:
            self._authenticate(session_token)

    def _authenticate(self, token: str):
        if not token.startswith("ais_sess_") or any(c.isspace() for c in token):
            raise ValueError("Invalid session token")
        self._http.headers["Authorization"] = "Bearer " + token

    def __enter__(self):
        return self

    def close(self):
        self._http.close()

    def __exit__(self, *_):
        self.close()

    _call = Client._call

    def signup(self, email: str, password: str, organization: str) -> Data:
        out = self._call(
            "POST",
            "account/signup",
            {"email": email, "password": password, "organization": organization},
        )
        self._authenticate(out["session_token"])
        return out

    def login(self, email: str, password: str) -> Data:
        out = self._call("POST", "account/login", {"email": email, "password": password})
        self._authenticate(out["session_token"])
        return out

    def logout(self) -> Data:
        result = self._call("POST", "account/logout")
        self._http.headers.pop("Authorization", None)
        return result

    def change_password(self, current_password: str, new_password: str) -> Data:
        return self._call(
            "POST",
            "account/password",
            {"current_password": current_password, "new_password": new_password},
        )

    def verify_email(self, token: str) -> Data:
        return self._call("POST", "account/verify-email", {"token": token})

    def me(self) -> Data:
        return self._call("GET", "account/me")

    def plans(self) -> Data:
        return self._call("GET", "plans")

    def create_organization(self, name: str) -> Data:
        return self._call("POST", "orgs", {"name": name})

    def organization(self, org: str) -> Data:
        return self._call("GET", f"orgs/{_identifier(org)}")

    def trust(self, org: str) -> Data:
        """Retrieve the public registry over a trusted connection for offline verification."""
        return self._call("GET", f"orgs/{_identifier(org)}/trust")

    def change_role(self, org: str, user: str, role: str) -> Data:
        return self._call(
            "PATCH", f"orgs/{_identifier(org)}/members/{_identifier(user)}", {"role": role}
        )

    def remove_member(self, org: str, user: str) -> Data:
        return self._call("DELETE", f"orgs/{_identifier(org)}/members/{_identifier(user)}")

    def change_plan(self, org: str, plan: str) -> Data:
        return self._call("POST", f"orgs/{_identifier(org)}/subscription", {"plan": plan})

    def members(self, org: str) -> list[Data]:
        return self._call("GET", f"orgs/{_identifier(org)}/members")

    def invite(self, org: str, email: str, role: str = "developer") -> Data:
        return self._call(
            "POST", f"orgs/{_identifier(org)}/invitations", {"email": email, "role": role}
        )

    def accept_invitation(self, token: str) -> Data:
        return self._call("POST", "account/invitations/accept", {"token": token})

    def api_keys(self, org: str) -> list[Data]:
        return self._call("GET", f"orgs/{_identifier(org)}/api-keys")

    def create_api_key(self, org: str, *, name: str, role: str, modules: list[str]) -> Data:
        """The returned ``key`` is shown once. Store it in a secret manager."""
        return self._call(
            "POST",
            f"orgs/{_identifier(org)}/api-keys",
            {"name": name, "role": role, "modules": modules},
        )

    def revoke_api_key(self, org: str, key_id: str) -> Data:
        return self._call("DELETE", f"orgs/{_identifier(org)}/api-keys/{_identifier(key_id)}")

    def usage(self, org: str, period: str | None = None) -> Data:
        return self._call("GET", f"orgs/{_identifier(org)}/usage", period=period)

    def billing_preview(self, org: str, period: str | None = None) -> Data:
        return self._call("GET", f"orgs/{_identifier(org)}/billing/preview", period=period)
