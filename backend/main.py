import json
import os
import re
from time import perf_counter
from typing import Literal

from anyio import CapacityLimiter
from anyio.lowlevel import RunVar
from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import ConsoleMetricExporter, PeriodicExportingMetricReader
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import ConsoleSpanExporter, SimpleSpanProcessor
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from starlette.concurrency import run_in_threadpool
from typing_extensions import TypedDict

from backend import SCHEMA_REVISION, accounts, missions, public_rate
from backend.core import Tenant, engine, known_credential
from backend.engines import datasets
from backend.modules import (
    agent_contract,
    agent_coverage,
    agent_economics,
    analysis,
    artifact_cache,
    assurance,
    attention,
    autonomy,
    certification,
    conclusion_web,
    discovery,
    exchange,
    expiration,
    failure_bank,
    federation,
    flow,
    lifecycle,
    observation_requests,
    passports,
    preview,
    preview_grants,
    privacy,
    pulse,
    pulse_collective,
    pulse_mission,
    pulse_trial,
    runtime,
    secure_sum,
    signal,
    source_catalog,
    sync,
    transfer,
    vault,
)

app = FastAPI(title="Agent Infrastructure Suite", version="0.1.0", redoc_url=None)
provider = TracerProvider()
if os.getenv("SUITE_TRACE_CONSOLE") == "1":
    provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))
tracer = provider.get_tracer("suite.api")
request_duration = None
if os.getenv("SUITE_METRICS_CONSOLE") == "1":
    meter_provider = MeterProvider(
        metric_readers=[PeriodicExportingMetricReader(ConsoleMetricExporter())]
    )
    request_duration = meter_provider.get_meter("suite.api").create_histogram(
        "http.server.request.duration", unit="s", description="Duration of HTTP requests"
    )


_db_slots = RunVar[CapacityLimiter]("ais_db_slots")


def db_slots():
    # Wait asynchronously, before a synchronous dependency checks out a connection.
    # Otherwise blocked checkouts can consume every worker needed to run the endpoints
    # that hold the first connections. Each ASGI event loop owns its own limiter.
    slots = _db_slots.get(None)
    if slots is None:
        slots = CapacityLimiter(15)  # pool_size 5 + max_overflow 10
        _db_slots.set(slots)
    return slots


def unique_fields(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate_field")
    return obj


ESCAPES = re.compile(r"\\u(?:0000|[dD][89a-fA-F])")
ANONYMOUS_BYTES = 64 * 1024


def storable(value):
    """PostgreSQL text holds no NUL, UTF-8 holds no lone surrogate: refuse them for every route."""
    pending = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, str):
            if re.search("[\x00\ud800-\udfff]", item):
                return False
        elif isinstance(item, dict):
            pending.extend(item)
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)
    return True


@app.middleware("http")
async def validate_json(request, call_next):
    if "\x00" in request.scope["path"] or b"%00" in request.scope.get("query_string", b""):
        return JSONResponse({"detail": "invalid_text"}, 422)
    if request.method == "POST" and request.scope["path"] == "/v1/datasets/fingerprint-stream":
        # Hash a stream before the route takes a database connection: slow uploads by one customer
        # must not hold the connections of the others. The route still authorizes the caller.
        async with db_slots():
            trusted = await run_in_threadpool(known_credential, request.headers)
        if not trusted:
            return JSONResponse({"detail": "invalid_key"}, 401)
        index = request.query_params.get("index", "")
        index = min(int(index), 2**62) if re.fullmatch("[0-9]{1,20}", index) else None
        stream = datasets.Stream(index=index)
        async for part in request.stream():
            if stream.total + len(part) > 256 * 1024 * 1024:
                return JSONResponse({"detail": "stream_too_large"}, 413)
            stream.update(part)
        request.state.stream, request._body = stream, b""
    elif request.method == "POST":
        maximum = 16 * 1024 * 1024
        if request.scope["path"].rstrip("/") in public_rate.PATHS:
            async with db_slots():
                refusal = await public_rate.check(request)
            if refusal is not None:
                return refusal
            maximum = public_rate.MAX_BYTES
        data, trusted = bytearray(), False
        async for part in request.stream():
            if len(data) + len(part) > maximum:
                return JSONResponse({"detail": "body_too_large"}, 413)
            data.extend(part)
            if len(data) > ANONYMOUS_BYTES and not trusted:
                # Parsing holds the event loop: nobody buys that time without a live credential.
                async with db_slots():
                    trusted = await run_in_threadpool(known_credential, request.headers)
                if not trusted:
                    return JSONResponse({"detail": "invalid_key"}, 401)
        if data:
            try:
                document = data.decode(json.detect_encoding(data))
                parsed = json.loads(document, object_pairs_hook=unique_fields)
            except (ValueError, RecursionError):
                return JSONResponse({"detail": "invalid_or_duplicate_json"}, 422)
            if ESCAPES.search(document) and not storable(parsed):
                return JSONResponse({"detail": "invalid_text"}, 422)
        request._body = bytes(data)
    if request.scope["path"] == "/v1/health":
        return await call_next(request)
    async with db_slots():
        return await call_next(request)


@app.middleware("http")
async def instrument(request, call_next):
    start = perf_counter() if request_duration is not None else None
    with tracer.start_as_current_span(
        "HTTP", record_exception=False, set_status_on_exception=False
    ) as span:
        status = None
        try:
            response = await call_next(request)
            status = response.status_code
            # A shared cache does not know X-API-Key: it could serve one customer's answer to another.
            response.headers.setdefault("Cache-Control", "no-store")
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
            return response
        except Exception:
            status = 500
            raise
        finally:
            route = request.scope.get("route")
            # Only known templates, never raw request paths, headers, queries or exceptions.
            method = request.method
            if method not in {
                "GET",
                "POST",
                "PUT",
                "DELETE",
                "PATCH",
                "HEAD",
                "OPTIONS",
                "TRACE",
                "CONNECT",
            }:
                method = "_OTHER"
            attributes = {"http.request.method": method}
            if route is not None:
                path = route.path
                if not path.startswith("/v1/") and request.scope["path"].startswith("/v1/"):
                    path = "/v1" + path
                attributes["http.route"] = path
                span.set_attribute("http.route", path)
                span.update_name(method + " " + path)
            if status is not None:
                attributes["http.response.status_code"] = status
                span.set_attribute("http.response.status_code", status)
                if start is not None:
                    request_duration.record(perf_counter() - start, attributes)


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse(
        {"detail": [{"field": e["loc"][:2], "code": e["type"]} for e in exc.errors()]}, 422
    )


@app.exception_handler(OperationalError)
async def database_interrupted(request, exc):
    """Connection lost, database restarting, or a statement over its time limit: nothing was committed
    by this answer, except when the connection broke during the commit itself. Retry with the same
    request_id."""
    return JSONResponse({"detail": "database_unavailable"}, 503, headers={"Retry-After": "2"})


class Capabilities(TypedDict):
    role: str
    modules: list[str]
    key_id: str
    organization: str


@app.get("/v1/capabilities", tags=["platform"])
def capabilities(ctx: Tenant) -> Capabilities:
    """Discover the key's current effective grants without consuming a monthly credit."""
    return {"role": ctx.role, "modules": ctx.grants, "key_id": ctx.source, "organization": ctx.org}


class Health(TypedDict):
    status: Literal["ok"]
    version: str


@app.get("/v1/health", tags=["platform"])
def health() -> Health:
    """Liveness only: no database access, no tenant data."""
    return {"status": "ok", "version": app.version}


@app.get("/v1/ready", tags=["platform"], responses={503: {"description": "Database unavailable"}})
def ready() -> Health:
    """Check that the application connection sees the expected migration."""
    try:
        with engine.connect() as conn:
            revision = conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one()
    except SQLAlchemyError as exc:
        raise HTTPException(503, "database_unavailable") from exc
    if revision != SCHEMA_REVISION:
        raise HTTPException(503, "schema_mismatch")
    return health()


for module in (
    accounts,
    analysis,
    artifact_cache,
    attention,
    assurance,
    missions,
    certification,
    discovery,
    agent_coverage,
    agent_contract,
    agent_economics,
    failure_bank,
    flow,
    lifecycle,
    observation_requests,
    passports,
    preview,
    preview_grants,
    exchange,
    pulse_trial,
    pulse,
    pulse_collective,
    pulse_mission,
    signal,
    conclusion_web,
    autonomy,
    runtime,
    source_catalog,
    federation,
    privacy,
    secure_sum,
    sync,
    transfer,
    vault,
    expiration,
):
    app.include_router(module.router, prefix="/v1")
