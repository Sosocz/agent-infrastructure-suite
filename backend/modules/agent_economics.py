from collections import Counter
from fractions import Fraction

from fastapi import APIRouter, HTTPException, Query

from backend import missions
from backend.canonical import ascii_digest
from backend.core import Tenant
from backend.engines.economics import budget_state, unit_cost
from backend.responses import Comparison, Forecast, Statement
from backend.schemas import Id, Input, Money

router = APIRouter(prefix="/economics", tags=["Agent Economics"])
router.post("/events")(missions.record)


class Budget(Input):
    job_id: Id
    limit_micros: Money


@router.post("/budgets")
def budget(spec: Budget, ctx: Tenant) -> Budget:
    job = ctx.get("job", spec.job_id, lock=True)
    body = job["body"]
    if "closed_at" in body:
        raise HTTPException(409, "job_closed")
    body["limit_micros"] = spec.limit_micros
    ctx.save(job, body)
    return spec


@router.get("/jobs/{id}")
def cost_report(id: str, ctx: Tenant) -> Statement:
    job = ctx.get("job", id)
    projection = missions.project(ctx, job)
    r = projection["costs"].copy()
    if "coverage" in ctx.grants:
        r["micros_per_validated_item"] = (
            unit_cost(r["total_micros"], projection["coverage"]["validated"])
            if r["settled"]
            else None
        )
    limit = job["body"].get("limit_micros")
    if limit is not None and "cost_upper_micros" in r:
        r["budget_state"] = budget_state(r, limit)
    return dict(
        **r,
        currency="EUR",
        limit_micros=limit,
        over_budget=limit is not None and r["total_micros"] > limit,
    )


@router.get("/compare")
def compare(ctx: Tenant) -> Comparison:
    models = Counter()
    accepted = spend = sample = 0
    items = item_spend = 0
    jobs = list(ctx.list("job", None))
    # Several hundred missions per read: one read each does not scale, one for all could be huge.
    pages = (jobs[i : i + 500] for i in range(0, len(jobs), 500))
    pairs = (
        pair for page in pages for pair in zip(page, missions.projections(ctx, page), strict=True)
    )
    for row, projection in pairs:
        bill = projection["costs"]
        models.update(bill["by_model"])
        if "coverage" in ctx.grants and "closed_at" in row["body"] and bill["settled"]:
            items += projection["coverage"]["validated"]
            item_spend += bill["total_micros"]
        if (
            "contracts" in ctx.grants
            and "contract" in row["body"]
            and "closed_at" in row["body"]
            and bill["settled"]
        ):
            sample += 1
            spend += bill["total_micros"]
            accepted += int(missions.check_contract(ctx, row, projection)["valid"])
    result = {
        "currency": "EUR",
        "by_model": dict(models),
        "evaluated_jobs": sample,
        "validated_jobs": accepted,
        "cost_per_validated_job_micros": round(Fraction(spend, accepted)) if accepted else None,
    }

    if "coverage" in ctx.grants:
        result["micros_per_validated_item"] = unit_cost(item_spend, items)
    return result


@router.get("/forecast")
def forecast(ctx: Tenant, jobs: int = Query(1, ge=1, le=100000)) -> Forecast:
    bills = (
        ctx.sql("""SELECT (body#>>'{snapshot,costs,total_micros}')::numeric FROM resources
        WHERE org=:org AND kind='job' AND body#>>'{snapshot,costs,settled}'='true'
        ORDER BY created_at DESC LIMIT 100""")
        .scalars()
        .all()
    )
    value = round(Fraction(int(sum(bills)) * jobs, len(bills))) if bills else None
    return {"currency": "EUR", "jobs": jobs, "sample": len(bills), "forecast_micros": value}


# Internal strict reservations. No public route, payment or dispatch permission.
# The same PostgreSQL transaction must commit before any external consumer acts.
def _credit_principal(ctx, *roles):
    ctx.allow(*roles)
    if (
        "economics" not in ctx.grants
        or not ctx.sql(
            """SELECT 1 FROM api_keys WHERE org=:org AND id=:source AND role=:role
        AND NOT revoked AND 'economics'=ANY(modules) FOR SHARE""",
            role=ctx.role,
        ).first()
    ):
        raise HTTPException(403, "inactive_economics_principal")


_CREDIT_POOL_ONLY = object()


def _credit_id(pool, operation=_CREDIT_POOL_ONLY):
    import hashlib
    import json

    from pydantic import TypeAdapter, ValidationError

    try:
        TypeAdapter(Id).validate_python(pool)
        if operation is not _CREDIT_POOL_ONLY:
            TypeAdapter(Id).validate_python(operation)
    except ValidationError as exc:
        raise HTTPException(422, "invalid_economic_identifier") from exc
    if operation is _CREDIT_POOL_ONLY:
        operation = ""
    return hashlib.sha256(json.dumps([pool, operation], separators=(",", ":")).encode()).hexdigest()


def _credit_digest(value):
    return ascii_digest(value)


def _credit_ms(ctx):
    return ctx.sql("SELECT floor(extract(epoch FROM clock_timestamp())*1000)::bigint").scalar_one()


def _credit_amount(value):
    if type(value) is not int or not 0 <= value <= 10**12:
        raise HTTPException(422, "invalid_credit_amount")


def _credit_signature(body, signature, key, domain):
    import json

    from cryptography.exceptions import InvalidSignature

    from backend.engines.keys import signing_key

    try:
        signing_key(key).verify(
            bytes.fromhex(signature),
            json.dumps(
                [domain, body], sort_keys=True, separators=(",", ":"), allow_nan=False
            ).encode(),
        )
    except (ValueError, TypeError, InvalidSignature) as exc:
        raise HTTPException(409, "invalid_economic_proof") from exc


def open_reservations(ctx, pool, cap, public_key, provider):
    """Manager provisions one test-only unit and an immutable provider trust pin."""
    _credit_principal(ctx, "manager")
    _credit_amount(cap)
    _credit_id(pool, provider)
    from backend.engines.keys import signing_key

    try:
        signing_key(public_key)
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, "invalid_provider_key") from exc
    return ctx.create(
        "economic_pool",
        {
            "pool": pool,
            "unit": "DEMO-credit-v1",
            "cap": cap,
            "free": cap,
            "held": 0,
            "spent": 0,
            "uncovered": 0,
            "frozen": False,
            "provider": provider,
            "public_key": public_key,
            "seq": 0,
            "head": "0" * 64,
        },
        id=_credit_id(pool),
    )


def _credit_pool(ctx, pool):
    return ctx.get("economic_pool", _credit_id(pool), lock=True)


def _credit_event(ctx, row, state, kind, operation, details):
    """Append the transition and update the projection in the caller's transaction."""
    balance = {k: state[k] for k in ("free", "held", "spent", "uncovered")}
    if any(type(n) is not int or n < 0 for n in balance.values()) or (
        balance["free"] + balance["held"] + balance["spent"] != state["cap"] + balance["uncovered"]
    ):
        raise RuntimeError("credit invariant")
    seq = row["body"]["seq"] + 1
    entry = {
        "pool": state["pool"],
        "seq": seq,
        "previous": row["body"]["head"],
        "kind": kind,
        "operation": operation,
        "actor": ctx.source,
        "details": details,
        "balances": balance,
    }
    head = _credit_digest(entry)
    ctx.create("economic_entry", entry | {"sha256": head}, id=_credit_id(state["pool"], str(seq)))
    state.update(seq=seq, head=head)
    ctx.save(row, state)


def reserve_credits(ctx, pool, quote, signature):
    """Reserve a verified hard bound. Replays never grant permission to send."""
    _credit_principal(ctx, "agent", "manager")
    row = _credit_pool(ctx, pool)
    state = row["body"].copy()
    required = {
        "org",
        "pool",
        "operation",
        "actor",
        "provider",
        "scope",
        "unit",
        "bound",
        "expires_ms",
        "quote_id",
    }
    if type(quote) is not dict or set(quote) != required:
        raise HTTPException(422, "invalid_quote")
    _credit_amount(quote["bound"])
    _credit_id(pool, quote["operation"])
    _credit_id(pool, quote["quote_id"])
    if (
        (quote["org"], quote["pool"], quote["actor"], quote["provider"], quote["unit"])
        != (ctx.org, pool, ctx.source, state["provider"], state["unit"])
        or not isinstance(quote["scope"], str)
        or not __import__("re").fullmatch("[a-f0-9]{64}", quote["scope"])
    ):
        raise HTTPException(409, "economic_scope_mismatch")
    if type(quote["expires_ms"]) is not int or not 0 < quote["expires_ms"] < 2**53:
        raise HTTPException(422, "invalid_expiry")
    _credit_signature(quote, signature, state["public_key"], "ais.economics.bound.v1")
    identity = _credit_id(pool, quote["operation"])
    existing = ctx.sql(
        "SELECT body FROM resources WHERE org=:org AND kind='economic_reservation' AND id=:id",
        id=identity,
    ).scalar_one_or_none()
    if existing is not None:
        if existing["quote"] != quote:
            raise HTTPException(409, "economic_identity_conflict")
        _credit_consistent(ctx, pool, existing)
        ctx.replay = True
        return existing
    if state["frozen"] or quote["expires_ms"] <= _credit_ms(ctx):
        raise HTTPException(409, "economic_reservation_unavailable")
    if state["free"] < quote["bound"]:
        raise HTTPException(409, "budget_exhausted")
    # Quote claims are unique across operation identities within the pool.
    ctx.create(
        "economic_quote",
        {"operation": quote["operation"], "pool": pool},
        id=_credit_digest(["quote", pool, quote["quote_id"]]),
    )
    reservation = {"operation": quote["operation"], "quote": quote, "state": "reserved"}
    ctx.create("economic_reservation", reservation, id=identity)
    state["free"] -= quote["bound"]
    state["held"] += quote["bound"]
    _credit_event(
        ctx, row, state, "reserved", quote["operation"], {"quote": quote, "signature": signature}
    )
    return reservation


def _credit_owned(ctx, pool, operation):
    row = ctx.get("economic_reservation", _credit_id(pool, operation), lock=True)
    _credit_consistent(ctx, pool, row["body"])
    if row["body"]["quote"]["actor"] != ctx.source:
        raise HTTPException(403, "economic_wrong_actor")
    return row


def mark_possible_effect(ctx, pool, operation):
    """One durable transition. No network or provider permission is created."""
    _credit_principal(ctx, "agent", "manager")
    row = _credit_pool(ctx, pool)
    state = row["body"].copy()
    reservation = _credit_owned(ctx, pool, operation)
    prior = reservation["body"]
    if (
        prior["state"] != "reserved"
        or state["frozen"]
        or prior["quote"]["expires_ms"] <= _credit_ms(ctx)
    ):
        raise HTTPException(409, "economic_reservation_unavailable")
    result = prior | {"state": "unknown"}
    ctx.save(reservation, result)
    _credit_event(ctx, row, state, "unknown", operation, {})
    return result


def mark_bound_attempt(ctx, pool, attempt):
    """Bind the DEMO reserve to a stored Verify attempt in its SQL transaction.

    Called after reserve_send, before commit; never performs I/O. Lock ordering
    stays Verify operation -> economic pool -> reservation. A failure must abort
    the caller's transaction, including reserve_send.
    """
    from backend.modules.runtime import _principal

    _credit_principal(ctx, "agent")
    if "verify" not in ctx.grants:
        raise HTTPException(403, "inactive_verify_principal")
    _principal(ctx, ctx.source, "agent")
    if (
        type(attempt) is not dict
        or attempt.get("organization") != ctx.org
        or attempt.get("actor") != ctx.source
        or not isinstance(attempt.get("operation"), str)
    ):
        raise HTTPException(409, "economic_attempt_mismatch")
    operation = attempt["operation"]
    stored = ctx.get("verify_operation", operation, lock=True)["body"]
    recorded = ctx.get("verify_attempt", operation)["body"]
    if (
        _credit_digest(recorded) != _credit_digest(attempt)
        or stored["state"] != "unknown"
        or stored["binding"] != attempt["binding"]
    ):
        raise HTTPException(409, "economic_attempt_mismatch")
    row = _credit_pool(ctx, pool)
    reservation = _credit_owned(ctx, pool, operation)["body"]
    quote = reservation["quote"]
    intent = attempt["intent"]
    if (
        (quote["org"], quote["pool"], quote["operation"], quote["actor"], quote["scope"])
        != (ctx.org, pool, operation, ctx.source, attempt["binding"])
        or row["body"]["pool"] != pool
        or quote["provider"] != intent["provider"]
        or row["body"]["provider"] != intent["provider"]
        or row["body"]["public_key"] != intent["provider_key"]
        or quote["unit"] != "DEMO-credit-v1"
        or row["body"]["unit"] != "DEMO-credit-v1"
    ):
        raise HTTPException(409, "economic_attempt_mismatch")
    # Waiting for the pool lock may have outlasted the approval deadline.
    if attempt["expires_ms"] <= _credit_ms(ctx):
        raise HTTPException(409, "approval_inactive")
    return mark_possible_effect(ctx, pool, operation)


def cancel_reservation(ctx, pool, operation):
    _credit_principal(ctx, "agent", "manager")
    row = _credit_pool(ctx, pool)
    reservation = _credit_owned(ctx, pool, operation)
    prior = reservation["body"]
    if prior["state"] != "reserved":
        ctx.replay = True
        return prior
    state = row["body"].copy()
    bound = prior["quote"]["bound"]
    state["free"] += bound
    state["held"] -= bound
    result = prior | {"state": "cancelled"}
    ctx.save(reservation, result)
    _credit_event(ctx, row, state, "cancelled", operation, {})
    return result


def settle_reservation(ctx, pool, proof, signature):
    """Only final independently signed usage releases the bound. Accept overrun in full."""
    _credit_principal(ctx, "manager")
    row = _credit_pool(ctx, pool)
    state = row["body"].copy()
    required = {
        "org",
        "pool",
        "operation",
        "provider",
        "scope",
        "unit",
        "amount",
        "usage_id",
        "outcome",
        "final",
    }
    if type(proof) is not dict or set(proof) != required:
        raise HTTPException(422, "invalid_receipt")
    _credit_amount(proof["amount"])
    _credit_id(pool, proof["operation"])
    _credit_id(pool, proof["usage_id"])
    _credit_signature(proof, signature, state["public_key"], "ais.economics.receipt.v1")
    if (
        proof["final"] is not True
        or proof["outcome"] not in ("charged", "no_effect_final")
        or (proof["outcome"] == "no_effect_final" and proof["amount"] != 0)
    ):
        raise HTTPException(409, "nonfinal_economic_proof")
    reservation = ctx.get("economic_reservation", _credit_id(pool, proof["operation"]), lock=True)
    prior = reservation["body"]
    _credit_consistent(ctx, pool, prior)
    q = prior["quote"]
    if any(proof[k] != q[k] for k in ("org", "pool", "operation", "provider", "scope", "unit")):
        raise HTTPException(409, "economic_scope_mismatch")
    if prior["state"] == "settled":
        if prior["receipt"] != proof:
            raise HTTPException(409, "conflicting_economic_receipt")
        ctx.replay = True
        return prior
    if prior["state"] != "unknown":
        raise HTTPException(409, "economic_effect_not_possible")
    # A provider usage ID cannot be assigned to two operations, even across pools.
    ctx.create(
        "economic_usage",
        {"pool": pool, "operation": proof["operation"]},
        id=_credit_digest([proof["provider"], proof["usage_id"]]),
    )
    bound = q["bound"]
    state["held"] -= bound
    state["spent"] += proof["amount"]
    state["free"] += max(0, bound - proof["amount"])
    state["uncovered"] += max(0, proof["amount"] - bound)
    state["frozen"] = state["frozen"] or proof["amount"] > bound
    result = prior | {"state": "settled", "receipt": proof}
    ctx.save(reservation, result)
    _credit_event(
        ctx, row, state, "settled", proof["operation"], {"receipt": proof, "signature": signature}
    )
    return result


def reservation_balance(ctx, pool):
    _credit_principal(ctx, "agent", "manager", "reader")
    body = _credit_pool(ctx, pool)["body"]
    return {k: body[k] for k in ("cap", "free", "held", "spent", "uncovered", "frozen", "unit")}


def rebuild_reservations(ctx, pool):
    """Read-only reconstruction of the local journal. No independent rollback claim."""
    _credit_principal(ctx, "manager")
    row = _credit_pool(ctx, pool)
    state = row["body"]
    entries = ctx.sql(
        """SELECT body FROM resources WHERE org=:org AND kind='economic_entry'
        AND body->>'pool'=:pool ORDER BY (body->>'seq')::bigint""",
        pool=pool,
    ).scalars()
    balance = {"free": state["cap"], "held": 0, "spent": 0, "uncovered": 0}
    operations = {}
    quotes = set()
    usages = set()
    head = "0" * 64
    seq = 0
    for stored in entries:
        item = {k: v for k, v in stored.items() if k != "sha256"}
        seq += 1
        if (
            item["seq"] != seq
            or item["previous"] != head
            or stored["sha256"] != _credit_digest(item)
        ):
            raise HTTPException(409, "economic_journal_inconsistent")
        head = stored["sha256"]
        op = item["operation"]
        details = item["details"]
        kind = item["kind"]
        prior = operations.get(op)
        if kind == "reserved" and prior is None:
            q = details["quote"]
            if (
                q["operation"] != op
                or q["pool"] != pool
                or q["org"] != ctx.org
                or q["unit"] != state["unit"]
                or q["quote_id"] in quotes
            ):
                raise HTTPException(409, "economic_journal_scope")
            _credit_signature(
                q, details["signature"], state["public_key"], "ais.economics.bound.v1"
            )
            _credit_amount(q["bound"])
            quotes.add(q["quote_id"])
            operations[op] = {"state": "reserved", "quote": q}
            balance["free"] -= q["bound"]
            balance["held"] += q["bound"]
        elif prior is not None and kind == "unknown" and prior["state"] == "reserved":
            prior["state"] = "unknown"
        elif prior is not None and kind == "cancelled" and prior["state"] == "reserved":
            prior["state"] = "cancelled"
            balance["free"] += prior["quote"]["bound"]
            balance["held"] -= prior["quote"]["bound"]
        elif prior is not None and kind == "settled" and prior["state"] == "unknown":
            receipt = details["receipt"]
            q = prior["quote"]
            _credit_signature(
                receipt, details["signature"], state["public_key"], "ais.economics.receipt.v1"
            )
            _credit_amount(receipt["amount"])
            if (
                receipt["final"] is not True
                or receipt["outcome"] not in ("charged", "no_effect_final")
                or (receipt["outcome"] == "no_effect_final" and receipt["amount"] != 0)
                or any(
                    receipt[k] != q[k]
                    for k in ("org", "pool", "operation", "provider", "scope", "unit")
                )
            ):
                raise HTTPException(409, "economic_journal_scope")
            usage = (receipt["provider"], receipt["usage_id"])
            if usage in usages:
                raise HTTPException(409, "economic_journal_usage_conflict")
            usages.add(usage)
            prior.update(state="settled", receipt=receipt)
            bound = q["bound"]
            balance["held"] -= bound
            balance["spent"] += receipt["amount"]
            balance["free"] += max(0, bound - receipt["amount"])
            balance["uncovered"] += max(0, receipt["amount"] - bound)
        else:
            raise HTTPException(409, "economic_journal_transition")
        if (
            balance != item["balances"]
            or min(balance.values()) < 0
            or (
                balance["free"] + balance["held"] + balance["spent"]
                != state["cap"] + balance["uncovered"]
            )
        ):
            raise HTTPException(409, "economic_journal_balance")
    if seq != state["seq"] or head != state["head"]:
        raise HTTPException(409, "economic_journal_head")
    snapshots = (
        ctx.sql(
            """SELECT kind,id,body FROM resources WHERE org=:org
        AND kind IN ('economic_reservation','economic_quote','economic_usage')
        AND (body->>'pool'=:pool OR body#>>'{quote,pool}'=:pool)""",
            pool=pool,
        )
        .mappings()
        .all()
    )
    expected = {}
    for op, value in operations.items():
        expected[("economic_reservation", _credit_id(pool, op))] = {"operation": op, **value}
        q = value["quote"]
        expected[("economic_quote", _credit_digest(["quote", pool, q["quote_id"]]))] = {
            "pool": pool,
            "operation": op,
        }
        if value["state"] == "settled":
            proof = value["receipt"]
            expected[("economic_usage", _credit_digest([proof["provider"], proof["usage_id"]]))] = {
                "pool": pool,
                "operation": op,
            }
    actual = {(row["kind"], row["id"]): row["body"] for row in snapshots}
    indexes_match = expected == actual
    result = dict(cap=state["cap"], **balance, unit=state["unit"], frozen=balance["uncovered"] > 0)
    return {
        "balance": result,
        "projection_matches": all(result[k] == state[k] for k in result) and indexes_match,
        "operations": operations,
        "seq": seq,
        "head": head,
        "scope": "local_journal_only",
    }


def _credit_consistent(ctx, pool, reservation):
    """Check the bounded operation history before trusting its mutable projection."""
    entries = ctx.sql(
        """SELECT body FROM resources WHERE org=:org AND kind='economic_entry'
        AND body->>'pool'=:pool AND body->>'operation'=:operation
        ORDER BY (body->>'seq')::bigint""",
        pool=pool,
        operation=reservation["operation"],
    ).scalars()
    expected = None
    for stored in entries:
        item = {k: v for k, v in stored.items() if k != "sha256"}
        if stored["sha256"] != _credit_digest(item):
            raise HTTPException(409, "economic_projection_divergence")
        kind = item["kind"]
        details = item["details"]
        if kind == "reserved" and expected is None:
            expected = {
                "operation": reservation["operation"],
                "state": "reserved",
                "quote": details["quote"],
            }
        elif expected is not None and kind == "unknown" and expected["state"] == "reserved":
            expected["state"] = "unknown"
        elif expected is not None and kind == "cancelled" and expected["state"] == "reserved":
            expected["state"] = "cancelled"
        elif expected is not None and kind == "settled" and expected["state"] == "unknown":
            expected.update(state="settled", receipt=details["receipt"])
        else:
            raise HTTPException(409, "economic_projection_divergence")
    if expected != reservation:
        raise HTTPException(409, "economic_projection_divergence")
