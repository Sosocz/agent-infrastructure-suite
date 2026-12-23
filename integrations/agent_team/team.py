"""Agent Sync as a team channel for coding agents (D-15). Shared by the MCP server and the hooks.

One process = one agent identity. The configuration file (never committed) holds that agent's
keys: an `agent` key (messages, claims, reservations), optionally a `reviewer` key (reviews) and a
`manager` key (adding tasks). A directory maps agent names to the public key IDs of every member,
so teammates are addressed by name. Local state (claimed epochs) survives restarts.

Nothing here retries a mutation blindly: a lost response is reported as unknown, with the
request_id to replay.
"""

import json
import os
import uuid
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from ais_client import APIError, Client

from integrations.agent_team.secret import unseal

KINDS = ("note", "review_request", "handoff", "alert")


class TeamError(Exception):
    pass


class Team:
    def __init__(self, config_path, *, transport=None):
        self.path = Path(config_path)
        cfg = unseal(json.loads(self.path.read_text(encoding="utf-8")))
        self.name = cfg["name"]
        self.url = cfg["api_url"]
        self.workspace = cfg["workspace"]
        self.directory = cfg["directory"]  # name -> {"agent": id, "reviewer": id?, "manager": id?}
        self.journal = cfg.get("journal")  # e.g. coord/claude.md, written by this agent only
        self.state_path = self.path.with_suffix(".state.json")
        self.metrics_path = self.path.with_name(self.path.stem + ".metrics.jsonl")
        # "api" when an agent drives Team directly; the hook and MCP server log their own output.
        self.channel = "api"
        kwargs = {"transport": transport} if transport else {}
        self.clients = {
            role: Client(self.url, key, **kwargs) for role, key in cfg["keys"].items() if key
        }
        # A new instance may resume a checkpoint. An existing worker must
        # never inherit a later claim made by a different instance.
        self._claims = self._state()["claims"]
        self._seen_epochs = {}
        self._held = {}  # Only receipts acquired by this instance, never another process.
        self.me = self.directory[self.name]["agent"]
        self.names = {
            key_id: name for name, ids in self.directory.items() for key_id in ids.values()
        }

    # -- helpers -------------------------------------------------------------------------
    def client(self, role="agent"):
        if role not in self.clients:
            raise TeamError(f"this agent has no {role} key")
        return self.clients[role]

    def _state(self):
        if self.state_path.exists():
            state = json.loads(self.state_path.read_text(encoding="utf-8"))
            if state.get("workspace") == self.workspace:
                return state
        return {"workspace": self.workspace, "claims": {}}

    def _checkpoint(self, task, claim, *, released=False):
        # Serialize only the local read-modify-write, never a network request.
        # The OS releases the file lock if the worker exits unexpectedly.
        with self.state_path.with_suffix(".lock").open("a+b") as lock:
            if os.name == "nt":
                import msvcrt

                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
            else:
                import fcntl

                fcntl.flock(lock, fcntl.LOCK_EX)
            state = self._state()
            current = state["claims"].get(task)
            if released:
                if current != claim:
                    return
                del state["claims"][task]
            else:
                if current and (current["revision"], current["epoch"]) > (
                    claim["revision"],
                    claim["epoch"],
                ):
                    return
                state["claims"][task] = claim
            tmp = self.state_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(state, indent=1), encoding="utf-8")
            os.replace(tmp, self.state_path)

    def _op(self, op, role="agent", request_id=None, **fields):
        return self.client(role).sync(
            op, request_id=request_id or uuid.uuid4().hex, workspace=self.workspace, **fields
        )

    def _id(self, name):
        if name not in self.directory:
            self.members()
        if name not in self.directory:
            raise TeamError(f"unknown teammate {name!r}; known: {sorted(self.directory)}")
        return self.directory[name]["agent"]

    def record(self, channel, name, chars_in, chars_out, **extra):
        """Characters this channel put into (out) or took from (in) the model's context."""
        line = {
            "at": datetime.now(UTC).isoformat(),
            "agent": self.name,
            "channel": channel,
            "name": name,
            "chars_in": chars_in,
            "chars_out": chars_out,
            **extra,
        }
        try:
            with open(self.metrics_path, "a", encoding="utf-8") as out:
                out.write(json.dumps(line) + "\n")
        except OSError:
            pass

    def _who(self, key_id):
        return self.names.get(key_id, key_id)

    def _log(self, line):
        if not self.journal:
            return
        stamp = datetime.now().strftime("%H:%M")
        with open(self.journal, "a", encoding="utf-8") as out:
            out.write(f"- [{stamp} via Agent Sync] {line}\n")

    # -- messages ------------------------------------------------------------------------
    def inbox(self):
        box = self.client().sync_inbox(self.workspace)
        for m in box["messages"]:
            m["from"] = self._who(m["sender"])
            if m.get("to"):
                m["to_name"] = self._who(m["to"])
        if self.channel == "api":
            self.record(
                "api",
                "inbox",
                0,
                sum(len(m["text"]) for m in box["messages"]),
                delivered=[m["seq"] for m in box["messages"]],
            )
        return box

    def ack(self, seq):
        return self._op("ack", seq=int(seq))

    def send(self, text, to=None, kind="note", task=None, journal=True):
        if kind not in KINDS:
            raise TeamError(f"kind must be one of {KINDS}")
        fields = {"text": text, "kind": kind}
        if to:
            fields["to"] = self._id(to)
        if task:
            fields["task"] = task
        receipt = self._op("send_message", **fields)
        if self.channel == "api":
            self.record("api", "send", len(text), 0)
        if journal:
            target = "@" + to if to else "@all"
            self._log(f"{target} ({kind}{', ' + task if task else ''}) : {text}")
        return receipt

    # -- presence ------------------------------------------------------------------------
    def presence(self, status, note=None):
        fields = {"status": status} | ({"note": note} if note else {})
        return self._op("presence", **fields)

    def members(self):
        out = self.client().sync_members(self.workspace)
        revision = out.get("directory_revision", 0)
        if revision < getattr(self, "_directory_revision", 0):
            raise TeamError("directory revision moved backwards")
        self._directory_revision = revision
        active = {r["member"] for r in out["members"] if r.get("active", True)}
        for alias, kid in out.get("agent_names", {}).items():
            if kid not in active or self.names.get(kid, alias) != alias:
                continue
            if alias in self.directory and self.directory[alias].get("agent") != kid:
                raise TeamError("directory name collision")
            self.directory.setdefault(alias, {"agent": kid})
            self.names[kid] = alias
        agents = {}
        for row in out["members"]:
            name = self._who(row["member"])
            entry = agents.setdefault(name, {"stated": None, "last_activity": None})
            if row["stated"]:
                entry["stated"] = row["stated"]
            if row["last_activity"] and (
                not entry["last_activity"] or row["last_activity"] > entry["last_activity"]
            ):
                entry["last_activity"] = row["last_activity"]
        return {"observed_at": out["observed_at"], "agents": agents}

    # -- reservations --------------------------------------------------------------------
    @staticmethod
    def normalize(path):
        p = str(path).replace("\\", "/").strip("/")
        while p.startswith("./"):
            p = p[2:]
        return p.lower() if os.name == "nt" else p

    def reserve(self, paths, minutes=10, purpose=None, *, epochs=None, request_id=None):
        names = [self.normalize(p) for p in paths]
        # File edits are resolved by hook.repo_relative. Never create an
        # independent lease under a junction or symlink spelling.
        root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()).resolve()
        for name in names:
            if ":" in name:  # generic non-path reservation label
                continue
            candidate = root
            for part in name.split("/"):
                candidate = candidate / part
                if candidate.is_symlink() or candidate.is_junction():
                    raise TeamError("Reserve the real repository path, not a linked alias.")
        if os.name == "nt":
            # Older clients may still hold mixed-case labels. Do not silently mint
            # another lease, even for this same caller, until those labels are released.
            wanted = set(names)
            aliases = [
                r
                for r in self.reservations()["reservations"]
                if self.normalize(r["resource"]) in wanted
                and r["resource"] != self.normalize(r["resource"])
            ]
            if aliases:
                self.record(
                    "conflict",
                    "reserve",
                    0,
                    0,
                    paths=names,
                    holders=[r["owner_name"] for r in aliases],
                )
                raise TeamError("Existing mixed-case reservation. Release it or wait for expiry.")
        fields = {"resources": names, "lease_seconds": int(minutes * 60)}
        if epochs is not None:
            fields["epochs"] = {self.normalize(k): v for k, v in epochs.items()}
        if request_id is not None:
            fields["request_id"] = request_id
        if purpose:
            fields["purpose"] = purpose
        try:
            receipt = self._op("reserve", **fields)
            # A request_id replay returns the original receipt, including
            # after renewal or release. Never roll local ownership backwards.
            for row in receipt["held"]:
                name, epoch = row["resource"], row["epoch"]
                if epoch > self._seen_epochs.get(name, 0):
                    self._seen_epochs[name] = self._held[name] = epoch
            return receipt
        except APIError as exc:
            if exc.code != "reserved":
                raise
            taken = [
                {
                    "resource": r["resource"],
                    "owner": self._who(r["owner"]),
                    "until": r["expires_at"],
                }
                for r in self.reservations()["reservations"]
                if r["resource"] in names
            ]
            self.record(
                "conflict", "reserve", 0, 0, paths=names, holders=[t["owner"] for t in taken]
            )
            raise TeamError(f"already reserved, nothing taken: {taken}") from exc

    def release(self, paths, *, epochs, request_id=None):
        """Use the original receipt, never discover a replacement epoch from the server."""
        if {self.normalize(p) for p in paths} != {self.normalize(p) for p in epochs}:
            raise TeamError("epochs must match all paths")
        try:
            receipt = self._op(
                "release", resources=sorted(epochs), epochs=epochs, request_id=request_id
            )
        except APIError as exc:
            # One stale member invalidates a batch. Only a singleton identifies it.
            if exc.code == "reservation_lost" and len(epochs) == 1:
                name, epoch = next(iter(epochs.items()))
                if self._held.get(name) == epoch:
                    self._held.pop(name, None)
            raise
        for name, epoch in epochs.items():
            self._seen_epochs[name] = max(epoch, self._seen_epochs.get(name, 0))
            if self._held.get(name) == epoch:
                self._held.pop(name, None)
        return receipt

    def reservations(self):
        out = self.client().sync_reservations(self.workspace)
        for r in out["reservations"]:
            r["owner_name"] = self._who(r["owner"])
        return out

    # -- tasks ---------------------------------------------------------------------------
    def tasks(self):
        out = self.client().sync_tasks(self.workspace)
        for t in out["tasks"]:
            t["owner_name"] = self._who(t["owner"]) if t.get("owner") else None
        return out

    def add_task(self, task, description, dependencies=()):
        digest = sha256(description.encode()).hexdigest()
        receipt = self._op(
            "add_task",
            role="manager",
            task=task,
            input_sha256=digest,
            dependencies=list(dependencies),
        )
        self.send(f"new task {task}: {description}", kind="note", task=task)
        return receipt

    def _status(self, task):
        return self.client().sync_task_status(self.workspace, task)

    def claim(self, task, minutes=30):
        current = self._status(task)
        lease = self._op(
            "claim_task", task=task, revision=current["revision"], lease_seconds=int(minutes * 60)
        )
        claim = {"revision": lease["revision"], "epoch": lease["epoch"]}
        self._claims[task] = claim
        self._checkpoint(task, claim)
        return lease

    def _fence(self, task):
        claim = self._claims.get(task)
        if not claim:
            raise TeamError(f"no local claim for {task}: claim it first")
        return {"task": task, **claim}

    def heartbeat(self, task, minutes=30):
        return self._op("heartbeat", **self._fence(task), lease_seconds=int(minutes * 60))

    def submit(self, task, result):
        digest = result if len(result) == 64 else sha256(result.encode()).hexdigest()
        return self._op("submit_result", **self._fence(task), result_sha256=digest)

    def request_review(self, task, reviewer):
        receipt = self._op("request_review", **self._fence(task))
        self.send(f"please review {task}", to=reviewer, kind="review_request", task=task)
        return receipt

    def review(self, task, verdict, comment=None):
        current = self._status(task)
        receipt = self._op(
            "review",
            role="reviewer",
            task=task,
            revision=current["revision"],
            epoch=current["epoch"],
            result_sha256=current["result_sha256"],
            verdict=verdict,
        )
        owner = self._who(current["owner"])
        if owner in self.directory:
            self.send(f"review {verdict}: {comment or ''}".strip(), to=owner, task=task)
        return receipt

    def release_task(self, task, to=None, note=None):
        receipt = self._op("release_task", **self._fence(task))
        claim = self._claims.pop(task)
        self._checkpoint(task, claim, released=True)
        if to:
            self.send(note or f"{task} is yours", to=to, kind="handoff", task=task)
        return receipt

    def handoff(self, to, note):
        """Before becoming unavailable: give back every lease and reservation, say so, mark limited."""
        released, failed = [], []
        for task in list(self._claims):
            try:
                self.release_task(task)
                released.append(task)
            except APIError as exc:
                failed.append({"task": task, "error": exc.code})
        mine = []
        for name, epoch in list(self._held.items()):
            try:
                self.release([name], epochs={name: epoch})
                mine.append(name)
            except APIError as exc:
                failed.append({"resource": name, "error": exc.code})
        text = f"handing over: tasks {released or 'none'}, paths {mine or 'none'}. {note}"
        self.send(text, to=to, kind="handoff")
        self.presence("limited", note[:280])
        return {"released_tasks": released, "failed": failed, "released_paths": mine}

    def resume(self):
        """After an interruption: what this agent still holds and what it has not read."""
        tasks = self.tasks()["tasks"]
        mine = [
            t
            for t in tasks
            if t.get("owner") == self.me and t["state"] == "leased" and t["lease_active"]
        ]
        live = {(m["task"], m["revision"], m["epoch"]) for m in mine}
        lost = [
            task
            for task, claim in self._claims.items()
            if (task, claim["revision"], claim["epoch"]) not in live
        ]
        return {
            "now": datetime.now(UTC).isoformat(),
            "leases": mine,
            "claims_no_longer_held": lost,
            "reservations": [
                r for r in self.reservations()["reservations"] if r["owner"] == self.me
            ],
            "unread": self.inbox()["unread"],
        }
