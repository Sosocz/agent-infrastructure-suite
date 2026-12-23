from base64 import b64decode
from binascii import Error
from hashlib import sha256
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import Field, StrictBool

from backend.canonical import utf8_v1
from backend.core import Tenant
from backend.engines import transfers
from backend.modules import expiration
from backend.responses import Page
from backend.schemas import Digest, Id, Input

router = APIRouter(prefix="/transfers", tags=["Agent Transfer"])


@router.get("")
def list_transfers(
    ctx: Tenant,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> Page:
    """Stored transfer manifests, newest first."""
    return ctx.page("transfer", limit, offset, exclude=("canonical_json",))


class TaskVersion(Input):
    deterministic: StrictBool | None = None
    inputs: Digest
    code: Digest
    rule: Digest
    tool: Digest
    parameters: Digest
    configuration: Digest
    parents: dict[Id, Digest] = Field(max_length=10000)
    sources: dict[Id, Id] = Field(default_factory=dict, max_length=128)


class RelativeSignature(Input):
    """Client opts in to retaining an experimental Transfer artifact."""

    profile: Literal["relative-cosine-v1"]
    alignment_id: Annotated[str, Field(pattern=r"^[a-z0-9._-]{1,64}$")]
    content_b64: Annotated[str, Field(min_length=4, max_length=344)]


class Manifest(Input):
    relative_signature: RelativeSignature | None = None
    versions: dict[Id, TaskVersion] | None = Field(default=None, max_length=10000)
    external: list[Id] | None = Field(default=None, max_length=10000)
    schema_version: Literal["1.0"] = "1.0"
    goal: Annotated[str, Field(min_length=1, max_length=512)]
    dependencies: dict[Id, list[Id]] = Field(min_length=1, max_length=10000)
    completed: list[Id] = Field(default_factory=list, max_length=10000)
    artifacts: dict[Id, Digest] = Field(default_factory=dict, max_length=10000)
    constraints: list[Id] = Field(default_factory=list, max_length=256)


@router.post("/validate")
def validate(spec: Manifest, ctx: Tenant) -> dict[str, list[str]]:
    if set(spec.artifacts) != set(spec.completed):
        raise HTTPException(422, "missing_or_unused_artifacts")
    packet = spec.relative_signature
    if packet is not None:
        key = f"{packet.profile}/{packet.alignment_id}"
        try:
            data = b64decode(packet.content_b64, validate=True)
        except (ValueError, Error) as exc:
            raise HTTPException(422, "invalid_relative_signature") from exc
        if (
            not 1 <= len(data) <= 256
            or 255 in data
            or spec.artifacts.get(key) != sha256(data).hexdigest()
        ):
            raise HTTPException(422, "invalid_relative_signature")
    try:
        plan = transfers.plan(spec.dependencies, spec.completed)
        if not set(spec.external or []) <= spec.dependencies.keys() or (
            spec.external and spec.versions is None
        ):
            raise ValueError("invalid_external_tasks")
        if spec.versions is not None:
            if spec.versions.keys() != spec.artifacts.keys():
                raise ValueError("incomplete_versions")
            for task, version in spec.versions.items():
                if version.parents != {p: spec.artifacts[p] for p in spec.dependencies[task]}:
                    raise ValueError("parent_mismatch")
        return plan
    except ValueError as exc:
        raise HTTPException(422, "invalid_dependencies") from exc


@router.post("/export")
def store(spec: Manifest, ctx: Tenant) -> dict[str, Any]:
    # The plan is recomputed locally. A declared digest does not attest execution.
    manifest = spec.model_dump(exclude_none=True)
    # No numeric fields or arbitrary Unicode object keys in this restricted profile.
    canonical = utf8_v1(manifest)
    body = {
        "manifest": manifest,
        "canonical_json": canonical.decode("utf-8"),
        "manifest_sha256": sha256(canonical).hexdigest(),
        "plan": validate(spec, ctx),
        "evidence": "declared",
        "reusable": [],
    }
    return ctx.create("transfer", body) | body


class Import(Manifest):
    content_b64: dict[Id, str] | None = None


@router.post("/import")
def restore(spec: Import, ctx: Tenant) -> dict[str, Any]:
    manifest = Manifest.model_validate(spec.model_dump(exclude={"content_b64"}))
    required = validate(manifest, ctx)["required_results"]
    if spec.content_b64 is None:
        return store(manifest, ctx)
    if set(spec.content_b64) != set(required):
        raise HTTPException(422, "required_artifacts_only")
    for item in required:
        try:
            actual = sha256(b64decode(spec.content_b64[item], validate=True)).hexdigest()
        except (ValueError, Error) as exc:
            raise HTTPException(422, "invalid_base64") from exc
        if actual != manifest.artifacts[item]:
            raise HTTPException(422, "artifact_mismatch")
    result = store(manifest, ctx)
    row = ctx.get("transfer", result["id"], lock=True)
    metadata = {"reusable": required, "evidence": "computed", "scope": "artifact_integrity_only"}
    if spec.versions is not None:
        metadata.update(reusable=[], integrity_checked=required)
    ctx.save(row, row["body"] | metadata)
    return result | metadata


@router.get("/{id}")
def retrieve(id: str, ctx: Tenant) -> dict[str, Any]:
    return ctx.get("transfer", id)["body"]


class Recheck(Input):
    current: dict[Id, TaskVersion] = Field(max_length=10000)
    authorized: list[Id] = Field(max_length=10000)
    content_b64: dict[Id, str] = Field(max_length=10000)
    external: list[Id] = Field(default_factory=list, max_length=10000)


@router.post("/{id}/revalidate")
def recheck(id: str, spec: Recheck, ctx: Tenant) -> dict[str, Any]:
    """A manager may narrow the task set. No grants, code or actions are imported."""
    ctx.allow("manager")
    m = ctx.get("transfer", id)["body"]["manifest"]
    previous = m.get("versions")
    if previous is None:
        raise HTTPException(409, "unversioned_manifest")
    if (
        not (spec.current.keys() | spec.content_b64.keys() | set(spec.authorized))
        <= previous.keys()
        or not set(spec.external) <= m["dependencies"].keys()
    ):
        raise HTTPException(422, "unknown_task")
    current = spec.model_dump(exclude_none=True)["current"]
    checked = set()
    for task, encoded in spec.content_b64.items():
        try:
            actual = sha256(b64decode(encoded, validate=True)).hexdigest()
        except (ValueError, Error) as exc:
            raise HTTPException(422, "invalid_base64") from exc
        if actual == m["artifacts"][task]:
            checked.add(task)
    source_ids = {s for v in previous.values() for s in v["sources"]}
    if source_ids and "knowledge" not in ctx.grants:
        raise HTTPException(403, "knowledge_required")
    rows = {s: ctx.get("source", s, lock=True) for s in sorted(source_ids)}
    now = expiration.clock(ctx)
    sources = {s: expiration.evaluate(row, now) for s, row in rows.items()}
    invalid = {
        task: sorted(
            s
            for s, version in v["sources"].items()
            if not sources[s]["usable"] or sources[s]["version"] != version
        )
        for task, v in previous.items()
    }
    invalid = {key: value for key, value in invalid.items() if value}
    uncertain = {
        t
        for t, v in previous.items()
        if v.get("deterministic") is not True or current.get(t, {}).get("deterministic") is not True
    }
    allowed = checked.intersection(spec.authorized) - invalid.keys() - uncertain
    result = transfers.revalidate(
        m["dependencies"],
        m["completed"],
        previous,
        current,
        allowed,
        set(m.get("external", [])) | set(spec.external),
    )
    return {
        **result,
        "invalid_sources": invalid,
        "determinism_unconfirmed": sorted(uncertain),
        "unchecked_or_mismatched": sorted(previous.keys() - checked),
        "as_of": now.isoformat(),
        "scope": "declared_dependencies_and_verified_bytes",
    }
