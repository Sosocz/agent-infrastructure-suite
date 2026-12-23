from base64 import b64decode
from binascii import Error
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from packaging.licenses import LICENSES
from pydantic import Field, StrictBool, field_validator

from backend.core import Tenant
from backend.engines import datasets
from backend.responses import Created, Page
from backend.schemas import Digest, Id, Input

router = APIRouter(prefix="/datasets", tags=["Dataset Passport"])


@router.get("")
def list_datasets(
    ctx: Tenant,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> Page:
    """Registered datasets, newest first."""
    return ctx.page("dataset", limit, offset)


class Blob(Input):
    content_b64: Annotated[str, Field(max_length=12_000_000)]

    def content(self):
        try:
            return b64decode(self.content_b64, validate=True)
        except (ValueError, Error) as exc:
            raise HTTPException(422, "invalid_base64") from exc


class Register(Blob):
    source: Id
    license: Annotated[str, Field(min_length=1, max_length=256)]
    personal_data: StrictBool | Literal["yes", "no", "unknown"]

    @field_validator("license")
    @classmethod
    def spdx(cls, value):
        record = LICENSES.get(value.lower())
        if not record or record["deprecated"]:
            raise ValueError("A current SPDX license identifier is required")
        return record["id"]


class Version(Blob):
    transformation: Id


class Verify(Blob):
    version: Annotated[int, Field(strict=True, ge=1)] | None = None


@router.post("/register")
def register(spec: Register, ctx: Tenant) -> Created:
    initial = {
        "version": 1,
        "evidence": {"fingerprint": "computed", "version": "computed", "parent": "computed"},
        "parent": None,
        "fingerprint": datasets.fingerprint(spec.content()),
    }
    body = spec.model_dump(exclude={"content_b64"})
    if type(spec.personal_data) is bool:
        body["personal_data"] = "yes" if spec.personal_data else "no"
    return ctx.create(
        "dataset",
        body
        | {
            "versions": [initial],
            "evidence": {
                "license": "declared",
                "source": "declared",
                "personal_data": "declared",
                "versions": "computed",
            },
        },
    )


@router.post("/{id}/versions")
def append(id: str, spec: Version, ctx: Tenant) -> dict[str, Any]:
    row = ctx.get("dataset", id, lock=True)
    versions = row["body"]["versions"]
    entry = {
        "version": len(versions) + 1,
        "parent": versions[-1]["fingerprint"]["sha256"],
        "fingerprint": datasets.fingerprint(spec.content()),
        "transformation": spec.transformation,
        "evidence": {
            "fingerprint": "computed",
            "transformation": "declared",
            "version": "computed",
            "parent": "computed",
        },
    }
    versions.append(entry)
    ctx.save(row, row["body"])
    return entry


@router.post("/{id}/verify")
def verify(id: str, spec: Verify, ctx: Tenant) -> dict[str, Any]:
    versions = ctx.get("dataset", id)["body"]["versions"]
    version = spec.version or len(versions)
    if version > len(versions):
        raise HTTPException(404, "version_not_found")
    return {
        "evidence": "computed",
        "matches": datasets.verify(spec.content(), versions[version - 1]["fingerprint"]),
    }


@router.get("/{id}/lineage")
def lineage(id: str, ctx: Tenant) -> list[dict[str, Any]]:
    return ctx.get("dataset", id)["body"]["versions"]


@router.get("/{id}/passport")
def passport(id: str, ctx: Tenant) -> dict[str, Any]:
    return ctx.get("dataset", id)["body"]


@router.post("/fingerprint-stream")
def streamed(
    request: Request, ctx: Tenant, index: int | None = Query(None, ge=0)
) -> dict[str, Any]:
    """Octet stream. Optionally construct one inclusion proof without persisting the content."""
    # Read and hashed by the entry middleware, before this request held a database connection.
    try:
        return request.state.stream.finish()
    except ValueError as exc:
        raise HTTPException(422, "invalid_block_index") from exc


class Block(Verify):
    index: Annotated[int, Field(strict=True, ge=0)]
    path: list[Digest] = Field(max_length=64)


@router.post("/{id}/verify-block")
def verify_block(id: str, spec: Block, ctx: Tenant) -> dict[str, bool]:
    versions = ctx.get("dataset", id)["body"]["versions"]
    version = spec.version or len(versions)
    if version > len(versions):
        raise HTTPException(404, "version_not_found")
    return {
        "matches": datasets.verify_block(
            spec.content(), spec.index, spec.path, versions[version - 1]["fingerprint"]
        )
    }
