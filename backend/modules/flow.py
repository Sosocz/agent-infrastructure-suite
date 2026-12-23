"""Flow Kernel on PostgreSQL: one row per flow, each operation locks only its footprint.

The acting identity is always the authenticated key (ctx.source), never a field of the request.
Model names are declared by the caller and recorded as lineage, not verified.
"""

from base64 import b64decode, b64encode
from binascii import Error as Base64Error
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import AwareDatetime, Field

from backend.core import Tenant
from backend.engines import flow as kernel
from backend.modules.certification import digest
from backend.schemas import Digest, Id, Input

router = APIRouter(prefix="/sync/flows", tags=["Sync"])
LEGACY = "flow_tree_v1"  # T78: one JSON document per tree; still names the tree ids
HEAD = "flow_tree_v2"
NODE = "flow_node_v2"
EFFECT = "flow_effect_v2"
ROLES = ("manager", "agent")
Key = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
Epoch = Annotated[int, Field(strict=True, ge=1, le=2**53 - 1)]
Micros = Annotated[int, Field(strict=True, ge=0, le=10**15)]
Rights = Annotated[list[Id], Field(max_length=64)]
Model = Annotated[str, Field(min_length=1, max_length=128)] | None
Heirs = Annotated[list[Key], Field(min_length=1, max_length=16)] | None
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


class Root(Input):
    request_id: Id
    flow: Id
    rights: Rights
    budget: Micros
    deadline: AwareDatetime
    model: Model = None


class Spawn(Input):
    op: Literal["spawn"]
    parent: Id
    child: Id
    epoch: Epoch
    rights: Rights
    budget: Micros
    deadline: AwareDatetime | None = None
    holder: Key | None = None
    group: Id | None = None
    model: Model = None
    lease_us: Annotated[int, Field(strict=True, ge=1000, le=86_400_000_000)] | None = None
    standby: Heirs = None


class Effect(Input):
    op: Literal["effect"]
    flow: Id
    epoch: Epoch
    key: Id
    right: Id
    cost: Micros
    payload_sha256: Digest


class Suspend(Input):
    op: Literal["suspend"]
    flow: Id
    epoch: Epoch
    state_sha256: Digest
    checkpoint_b64: Annotated[str, Field(max_length=87384)] | None = None
    obligations: Annotated[list[Id], Field(max_length=256)] = Field(default_factory=list)
    heirs: Heirs = None


class Resume(Input):
    op: Literal["resume"]
    flow: Id
    epoch: Epoch
    continuation_sha256: Digest
    model: Model = None


class ReadCheckpoint(Input):
    op: Literal["read_checkpoint"]
    flow: Id
    epoch: Epoch


class Commit(Input):
    op: Literal["commit"]
    flow: Id
    epoch: Epoch
    result_sha256: Digest


class Renew(Input):
    op: Literal["renew"]
    flow: Id
    epoch: Epoch


class Reclaim(Input):
    op: Literal["reclaim"]
    flow: Id


class Control(Input):
    flow: Id
    via: Id
    epoch: Epoch


class Preempt(Control):
    op: Literal["preempt"]
    heirs: Heirs = None


class Cancel(Control):
    op: Literal["cancel"]


class Revoke(Control):
    op: Literal["revoke"]
    rights: Annotated[list[Id], Field(min_length=1, max_length=64)]


Operation = Annotated[
    Spawn
    | Effect
    | Suspend
    | Resume
    | ReadCheckpoint
    | Commit
    | Renew
    | Reclaim
    | Preempt
    | Cancel
    | Revoke,
    Field(discriminator="op"),
]


def now_us(ctx):
    return ctx.sql("SELECT (EXTRACT(EPOCH FROM clock_timestamp()) * 1000000)::bigint").scalar_one()


def us(moment):
    return (moment - EPOCH) // timedelta(microseconds=1)


def run(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except kernel.KernelError as error:
        raise HTTPException(error.status, error.code) from error


def holder_exists(ctx, key):
    """A delegated holder must be a live key of this organization with the Sync grant."""
    found = ctx.sql(
        """SELECT 1 FROM api_keys WHERE org=:org AND id=:key AND NOT revoked
        AND role IN ('manager','agent') AND 'sync'=ANY(modules)""",
        key=key,
    ).first()
    if not found:
        raise HTTPException(422, "holder_not_eligible")


def eligible(ctx, me, keys):
    for key in sorted(set(keys or [])):
        if key != me:
            holder_exists(ctx, key)


def node_id(tree, fid):
    return tree + ":" + fid  # the tree is a fixed-length digest: ids never collide


def effect_id(tree, key):
    return tree + "#" + key


LOCKS = {"peek": "", "share": " FOR SHARE", "update": " FOR UPDATE"}


class Footprint:
    """Loads the flows an operation names, with the lock the kernel asks for, in its order."""

    def __init__(self, ctx, tree):
        self.ctx, self.tree, self.rows, self.modes = ctx, tree, {}, {}

    def read(self, fids, mode):
        wanted = [f for f in fids if self.modes.get(f) in (None, "peek")]
        if wanted:
            ids = [node_id(self.tree, f) for f in wanted]
            # "C" ordering equals the kernel's sorted() order on these ASCII ids.
            for row in self.ctx.sql(
                """SELECT id,kind,version,body FROM resources
                WHERE org=:org AND kind=:kind AND id=ANY(:ids) ORDER BY id COLLATE "C\""""
                + LOCKS[mode],
                kind=NODE,
                ids=ids,
            ).mappings():
                fid = row["body"]["id"]
                self.rows[fid], self.modes[fid] = row, mode
        return {f: self.rows[f]["body"] for f in fids if f in self.rows}


def head(ctx, tree, *, lock=False):
    """The v2 tree header. A tree stored by T78 (one v1 document) is converted on first use."""
    found = (
        ctx.sql(
            "SELECT id,kind,version,body FROM resources WHERE org=:org AND kind=:kind AND id=:id"
            + (" FOR UPDATE" if lock else ""),
            kind=HEAD,
            id=tree,
        )
        .mappings()
        .one_or_none()
    )
    if found is not None:
        return found
    # The runtime role may not DELETE: the T78 row stays, compacted to a marker that anchors the
    # tree id. It is locked first, so concurrent first uses convert once (review by Codex1).
    legacy = (
        ctx.sql(
            "SELECT id,kind,version,body FROM resources WHERE org=:org AND kind=:kind AND id=:id"
            " FOR UPDATE",
            kind=LEGACY,
            id=tree,
        )
        .mappings()
        .one_or_none()
    )
    if legacy is None:
        raise HTTPException(404, "not_found")
    old = legacy["body"]
    if "state" not in old:  # converted by a request that held the lock before this one
        if old.get("migrated") != HEAD:
            raise HTTPException(500, "flow_migration_inconsistent")
        again = (
            ctx.sql(
                "SELECT id,kind,version,body FROM resources"
                " WHERE org=:org AND kind=:kind AND id=:id" + (" FOR UPDATE" if lock else ""),
                kind=HEAD,
                id=tree,
            )
            .mappings()
            .one_or_none()
        )
        if again is None:
            raise HTTPException(500, "flow_migration_inconsistent")
        return again
    state = kernel.upgrade(old["state"])
    for fid, flow in state["flows"].items():
        ctx.create(NODE, flow, id=node_id(tree, fid))
    for key, receipt in state["effects"].items():
        ctx.create(EFFECT, receipt, id=effect_id(tree, key))
    ctx.create(HEAD, {"plan": old["plan"], "root": old["root"], "size": state["size"]}, id=tree)
    ctx.save(legacy, {"plan": old["plan"], "root": old["root"], "migrated": HEAD})
    return head(ctx, tree, lock=lock)


@router.post("")
def create_tree(spec: Root, ctx: Tenant) -> dict[str, Any]:
    """Create a flow tree whose root is held by the caller."""
    ctx.allow(*ROLES)
    ident = digest([LEGACY, ctx.org, ctx.source, spec.request_id])
    plan = spec.model_dump(mode="json")
    ctx.sql("SELECT pg_advisory_xact_lock(hashtextextended(:token,0))", token=LEGACY + ident)
    try:
        previous = head(ctx, ident)["body"]
    except HTTPException:
        previous = None
    if previous:
        if previous["plan"] != plan:
            raise HTTPException(409, "request_id_conflict")
        ctx.replay = True
        return {"tree": ident, "root": spec.flow, "epoch": 1}
    state = kernel.empty()
    run(
        kernel.create,
        state,
        spec.flow,
        ctx.source,
        spec.rights,
        spec.budget,
        us(spec.deadline),
        now_us(ctx),
        model=spec.model,
    )
    ctx.create(NODE, state["flows"][spec.flow], id=node_id(ident, spec.flow))
    ctx.create(HEAD, {"plan": plan, "root": spec.flow, "size": 1}, id=ident)
    return {"tree": ident, "root": spec.flow, "epoch": 1}


def call(spec, state, me, now):
    match spec:
        case Spawn():
            return run(
                kernel.spawn,
                state,
                spec.parent,
                spec.child,
                me,
                spec.epoch,
                now,
                rights=spec.rights,
                budget=spec.budget,
                deadline=None if spec.deadline is None else us(spec.deadline),
                holder=spec.holder,
                group=spec.group,
                model=spec.model,
                lease_us=spec.lease_us,
                standby=spec.standby or (),
            )
        case Effect():
            return run(
                kernel.effect,
                state,
                spec.flow,
                me,
                spec.epoch,
                now,
                key=spec.key,
                right=spec.right,
                cost=spec.cost,
                payload_sha256=spec.payload_sha256,
            )
        case Suspend():
            return run(
                kernel.suspend,
                state,
                spec.flow,
                me,
                spec.epoch,
                now,
                state_sha256=spec.state_sha256,
                obligations=spec.obligations,
                heirs=spec.heirs,
            )
        case Resume():
            return run(
                kernel.resume,
                state,
                spec.flow,
                me,
                spec.epoch,
                now,
                continuation_sha256=spec.continuation_sha256,
                model=spec.model,
            )
        case Commit():
            return run(
                kernel.commit,
                state,
                spec.flow,
                me,
                spec.epoch,
                now,
                result_sha256=spec.result_sha256,
            )
        case Renew():
            return run(kernel.renew, state, spec.flow, me, spec.epoch, now)
        case Reclaim():
            return run(kernel.reclaim, state, spec.flow, me, now)
        case Preempt():
            return run(
                kernel.preempt, state, spec.flow, me, spec.via, spec.epoch, now, heirs=spec.heirs
            )
        case Cancel():
            return run(kernel.cancel, state, spec.flow, me, spec.via, spec.epoch, now)
        case Revoke():
            return run(
                kernel.revoke, state, spec.flow, me, spec.via, spec.epoch, now, rights=spec.rights
            )


@router.post("/{tree}/ops")
def operate(tree: Digest, spec: Operation, ctx: Tenant) -> dict[str, Any]:
    """Apply one kernel operation as the authenticated key.

    Only the flows the operation names are locked (kernel.footprint), top-down: operations on
    disjoint flows of one tree run in parallel, with the guarantees of the serialized kernel.
    """
    ctx.allow(*ROLES)
    me = ctx.source
    match spec:
        case Spawn():
            if spec.holder is not None and spec.holder != me:
                holder_exists(ctx, spec.holder)
            eligible(ctx, me, spec.standby)
        case Suspend() | Preempt():
            eligible(ctx, me, spec.heirs)
    header = head(ctx, tree, lock=isinstance(spec, Spawn))  # spawns serialize on the header
    loaded = Footprint(ctx, tree)
    if isinstance(spec, ReadCheckpoint):
        flow = loaded.read([spec.flow], "share").get(spec.flow)
        if flow is None:
            raise HTTPException(404, "not_found")
        run(kernel._holder, flow, me, spec.epoch, now_us(ctx))
        record = ctx.get("flow_checkpoint", node_id(tree, spec.flow))["body"]
        if record["resume_epoch"] != spec.epoch:
            raise HTTPException(404, "checkpoint_unavailable")
        return {"checkpoint_b64": record["checkpoint_b64"], "state_sha256": record["state_sha256"]}
    kernel.footprint(spec.model_dump(), loaded.read)
    state = kernel.empty()
    state["size"] = header["body"]["size"]
    state["flows"] = {f: deepcopy(r["body"]) for f, r in loaded.rows.items()}
    if isinstance(spec, Effect):
        done = ctx.sql(
            "SELECT body FROM resources WHERE org=:org AND kind=:kind AND id=:id",
            kind=EFFECT,
            id=effect_id(tree, spec.key),
        ).scalar_one_or_none()
        if done is not None:
            state["effects"][spec.key] = done
    now = now_us(ctx)  # read after every lock is held: the operation's linearization point
    receipt = call(spec, state, me, now)
    if isinstance(spec, Suspend) and spec.checkpoint_b64 is not None:
        try:
            raw = b64decode(spec.checkpoint_b64, validate=True)
        except (Base64Error, ValueError) as error:
            raise HTTPException(422, "invalid_checkpoint_encoding") from error
        if len(raw) > 65536 or b64encode(raw).decode("ascii") != spec.checkpoint_b64:
            raise HTTPException(422, "invalid_checkpoint_encoding")
        if sha256(raw).hexdigest() != spec.state_sha256:
            raise HTTPException(422, "checkpoint_digest_mismatch")
        identity = node_id(tree, spec.flow)
        record = {
            "checkpoint_b64": spec.checkpoint_b64,
            "state_sha256": spec.state_sha256,
            "resume_epoch": receipt["epoch"] + 1,
        }
        # The operation already holds the flow's exclusive row lock.
        existing = (
            ctx.sql(
                "SELECT * FROM resources WHERE org=:org AND kind='flow_checkpoint' AND id=:id",
                id=identity,
            )
            .mappings()
            .one_or_none()
        )
        if existing is None:
            ctx.create("flow_checkpoint", record, id=identity)
        else:
            ctx.save(existing, record)
    if receipt.get("replayed"):
        ctx.replay = True
        return receipt
    if kernel.check(state, footprint_only=True):  # defensive: the model checker says unreachable
        raise HTTPException(500, "kernel_invariant_violation")
    if isinstance(spec, Effect):
        try:
            ctx.create(EFFECT, receipt, id=effect_id(tree, spec.key))
        except HTTPException as clash:  # the same key, used concurrently on another flow
            raise HTTPException(409, "effect_key_conflict") from clash
    for fid, flow in state["flows"].items():
        row = loaded.rows.get(fid)
        if row is None:
            ctx.create(NODE, flow, id=node_id(tree, fid))
        elif flow != row["body"]:
            if loaded.modes[fid] != "update":
                raise HTTPException(500, "kernel_invariant_violation")
            ctx.save(row, flow)
    if isinstance(spec, Spawn):
        body = header["body"]
        ctx.save(header, body | {"size": state["size"]})
    return receipt


@router.get("/{tree}")
def tree_status(tree: Digest, ctx: Tenant) -> dict[str, Any]:
    """Every flow with its holder, epoch, rights, budget and sealed continuation."""
    ctx.allow(*ROLES, "reader")
    head(ctx, tree)  # 404 for an unknown tree; converts a T78 tree on first use
    # One statement, so one snapshot: a spawn committed meanwhile is seen in full or not at all
    # (review by Codex1). The tree id is hexadecimal, so the prefixes hold no LIKE wildcard.
    nodes, effects = ctx.sql(
        """SELECT coalesce(jsonb_agg(body), '[]'::jsonb),
                  (SELECT count(*) FROM resources
                   WHERE org=:org AND kind=:effect AND id LIKE :effects)
           FROM resources WHERE org=:org AND kind=:node AND id LIKE :nodes""",
        node=NODE,
        effect=EFFECT,
        nodes=tree + ":%",
        effects=tree + "#%",
    ).one()
    state = kernel.empty()
    state["flows"] = {f["id"]: f for f in nodes}
    state["size"] = len(nodes)
    return {
        "tree": tree,
        "flows": {fid: kernel.view(state, fid) for fid in sorted(state["flows"])},
        "effects": effects,
        "seq": sum(f["seq"] for f in state["flows"].values()),
    }
