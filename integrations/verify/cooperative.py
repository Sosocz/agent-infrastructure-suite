"""Operator-provisioned destinations for the existing committed Verify protocol."""

from dataclasses import dataclass
from types import MappingProxyType
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Provider:
    identity: str
    public_key: str
    policy: str
    version: str
    action: str
    target: str
    endpoint: str
    economic_pool: str | None = None


class Connector:
    def __init__(self, providers, *, credential, timeout=5, recovery_guard=None):
        records = {p.identity: p for p in providers}
        if len(records) != len(providers):
            raise ValueError("duplicate provider")
        for p in providers:
            u = urlsplit(p.endpoint)
            if (
                u.scheme != "http"
                or u.hostname not in {"127.0.0.1", "::1"}
                or u.username
                or u.password
                or u.fragment
                or u.query
            ):
                raise ValueError("local operator destination required")
            if len(bytes.fromhex(p.public_key)) != 32:
                raise ValueError("invalid provider key")
        if not credential:
            raise ValueError("provider credential required")
        if recovery_guard is not None and not callable(recovery_guard):
            raise ValueError("recovery authority must issue a ticket")
        self.recovery_guard = recovery_guard
        self.providers = MappingProxyType(records)
        self.credential = credential
        self.timeout = timeout

    def check(self, intent):
        p = self.providers[intent.provider]
        if (intent.provider_key, intent.policy, intent.version, intent.action, intent.target) != (
            p.public_key,
            p.policy,
            p.version,
            p.action,
            p.target,
        ):
            raise ValueError("unapproved provider binding")
        return p

    def approve(self, ctx, approval, actor, intent, expires_ms):
        from backend.modules import runtime

        self.check(intent)
        return runtime.approve(ctx, approval, actor, intent, expires_ms)

    def dispatch(self, transaction, approval, intent, epoch):
        provider = self.check(intent)
        if self.recovery_guard is None:
            raise PermissionError("independent recovery authority required")
        import httpx

        from backend.modules import runtime

        funding = None

        def reserve_funds(ctx, attempt):
            nonlocal funding
            from backend.modules.agent_economics import mark_bound_attempt

            funding = mark_bound_attempt(ctx, provider.economic_pool, attempt)

        def send_once(attempt):
            ticket = self.recovery_guard(attempt)
            if (
                not isinstance(ticket, str)
                or not ticket
                or len(ticket) > 256
                or not ticket.isascii()
                or any(ord(c) < 33 or ord(c) > 126 for c in ticket)
            ):
                raise ValueError("invalid recovery ticket")
            headers = {
                "Authorization": "Bearer " + self.credential,
                "X-AIS-Recovery-Ticket": ticket,
            }
            if provider.economic_pool is not None:
                if funding is None:
                    raise ValueError("committed economic reservation required")
                headers["X-AIS-Economic-Pool"] = provider.economic_pool
                headers["X-AIS-Economic-Quote-Id"] = funding["quote"]["quote_id"]
            # A network exception leaves the committed attempt unknown. Never retry I/O here.
            with httpx.Client(
                timeout=self.timeout, trust_env=False, follow_redirects=False
            ) as client:
                response = client.post(
                    provider.endpoint,
                    json=attempt,
                    headers=headers,
                )
                response.raise_for_status()
                return response.json()

        return runtime.dispatch_once(
            transaction,
            approval,
            intent,
            epoch,
            send_once,
            before_send_commit=reserve_funds if provider.economic_pool is not None else None,
        )
