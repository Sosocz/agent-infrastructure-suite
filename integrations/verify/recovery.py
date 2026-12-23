"""Operator-owned local recovery fence, kept outside the PostgreSQL restore set.

This fixture adapter protects PostgreSQL-only rollback. It assumes an honest
operator and a durable independent directory. Same-user file tampering and
joint rollback of both stores remain outside its guarantee. No network service.
"""

import json
import sqlite3
import stat
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


def _canonical(obj):
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


class RecoveryRefused(ValueError):
    pass


class RecoveryAuthority:
    def __init__(self, path, organization, epoch):
        self.path = Path(path).absolute()
        if type(epoch) is not int or epoch < 1:
            raise RecoveryRefused("invalid authority incarnation")
        self.org = organization
        self.epoch = epoch

    @classmethod
    def provision(
        cls, path, organization, epoch, policy, provider, provider_key, *, actors=(), approvers=()
    ):
        """Operator only. No overwrite. Starts closed and contains no private key."""
        path = Path(path).absolute()
        if not path.parent.is_dir() or any(
            p.is_symlink() or p.is_junction() for p in (path.parent, *path.parent.parents)
        ):
            raise RecoveryRefused("independent directory required")
        with path.open("xb"):
            pass
        instance = cls(path, organization, epoch)
        with instance._transaction() as db:
            db.executescript("""
                CREATE TABLE authority (org TEXT PRIMARY KEY,epoch INTEGER NOT NULL,
                    policy TEXT NOT NULL,provider TEXT NOT NULL,public_key TEXT NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE principals(org TEXT NOT NULL,identity TEXT NOT NULL,role TEXT NOT NULL,
                    active INTEGER NOT NULL, PRIMARY KEY(org,identity,role));
                CREATE TABLE attempts (org TEXT NOT NULL,operation TEXT NOT NULL,ticket TEXT UNIQUE NOT NULL,
                    epoch INTEGER NOT NULL,attempt TEXT NOT NULL,state TEXT NOT NULL,
                    outcome TEXT,signature TEXT,PRIMARY KEY(org,operation));
            """)
            db.execute(
                "INSERT INTO authority(org,epoch,policy,provider,public_key) VALUES (?,?,?,?,?)",
                (organization, epoch, policy, provider, provider_key),
            )
            for role, identities in (("actor", actors), ("approver", approvers)):
                db.executemany(
                    "INSERT INTO principals VALUES (?,?,?,1)",
                    [(organization, identity, role) for identity in set(identities)],
                )
        return instance

    def set_principal(self, identity, role, active):
        """Operator fixture pin, independent of restored PostgreSQL memberships."""
        if role not in ("actor", "approver") or type(active) is not bool:
            raise RecoveryRefused("invalid principal update")
        with self._transaction() as db:
            self._head(db, enabled=False)
            db.execute(
                "INSERT INTO principals VALUES (?,?,?,?) ON CONFLICT(org,identity,role) DO UPDATE SET active=excluded.active",
                (self.org, identity, role, int(active)),
            )

    @contextmanager
    def _transaction(self):
        if any(p.is_symlink() or p.is_junction() for p in (self.path, *self.path.parents)):
            raise RecoveryRefused("linked authority unavailable")
        try:
            if not stat.S_ISREG(self.path.stat().st_mode):
                raise RecoveryRefused("authority unavailable")
            db = sqlite3.connect(
                self.path.as_uri() + "?mode=rw", uri=True, timeout=5, isolation_level=None
            )
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
                db.commit()
            except BaseException:
                db.rollback()
                raise
            finally:
                db.close()
        except (OSError, sqlite3.Error) as exc:
            raise RecoveryRefused("authority unavailable") from exc

    def _head(self, db, *, enabled=True):
        row = db.execute("SELECT * FROM authority WHERE org=?", (self.org,)).fetchone()
        if row is None or row["epoch"] != self.epoch or (enabled and not row["enabled"]):
            raise RecoveryRefused("authority closed or incarnation changed")
        return row

    def open(self):
        """Explicit operator activation after recovery. Unknown attempts block the pool."""
        with self._transaction() as db:
            self._head(db, enabled=False)
            if db.execute(
                "SELECT 1 FROM attempts WHERE org=? AND state<>'settled'", (self.org,)
            ).fetchone():
                raise RecoveryRefused("unresolved external effect")
            db.execute("UPDATE authority SET enabled=1 WHERE org=?", (self.org,))

    def freeze(self):
        """Monotone closure. Existing instances become stale immediately."""
        with self._transaction() as db:
            self._head(db, enabled=False)
            epoch = self.epoch + 1
            db.execute("UPDATE authority SET epoch=?,enabled=0 WHERE org=?", (epoch, self.org))
            return epoch

    def _binding(self, db, attempt, head):
        intent = attempt.get("intent", {})
        for role, identity in (
            ("actor", attempt.get("actor")),
            ("approver", attempt.get("approver")),
        ):
            if not db.execute(
                "SELECT 1 FROM principals WHERE org=? AND identity=? AND role=? AND active=1",
                (self.org, identity, role),
            ).fetchone():
                raise RecoveryRefused("current principal unavailable")
        if (
            attempt.get("organization") != self.org
            or intent.get("policy") != head["policy"]
            or intent.get("provider") != head["provider"]
            or intent.get("provider_key") != head["public_key"]
            or not attempt.get("operation")
            or attempt.get("provider_idempotency_key") != attempt["operation"]
        ):
            raise RecoveryRefused("authority binding mismatch")

    def __call__(self, attempt):
        """Record a never-reused operation tombstone before the HTTP call."""
        with self._transaction() as db:
            head = self._head(db)
            self._binding(db, attempt, head)
            ticket = uuid4().hex
            try:
                db.execute(
                    "INSERT INTO attempts(org,operation,ticket,epoch,attempt,state) VALUES (?,?,?,?,?,'claimed')",
                    (self.org, attempt["operation"], ticket, self.epoch, _canonical(attempt)),
                )
            except sqlite3.IntegrityError as exc:
                raise RecoveryRefused("operation already admitted") from exc
        return ticket

    def consume(self, ticket, attempt):
        """Called by the cooperative destination immediately before its effect."""
        with self._transaction() as db:
            head = self._head(db)
            self._binding(db, attempt, head)
            row = db.execute(
                "SELECT * FROM attempts WHERE org=? AND ticket=?", (self.org, ticket)
            ).fetchone()
            if (
                row is None
                or row["epoch"] != self.epoch
                or row["state"] != "claimed"
                or row["attempt"] != _canonical(attempt)
            ):
                raise RecoveryRefused("destination fence rejected")
            db.execute(
                "UPDATE attempts SET state='consumed' WHERE org=? AND ticket=?", (self.org, ticket)
            )

    def finish(self, ticket, outcome, signature):
        """Verify final provider evidence. Available while closed or on an older incarnation."""
        from backend.modules.runtime import verify_proof

        with self._transaction() as db:
            row = db.execute(
                "SELECT * FROM attempts WHERE org=? AND ticket=?", (self.org, ticket)
            ).fetchone()
            if row is None:
                raise RecoveryRefused("unknown authority ticket")
            attempt = json.loads(row["attempt"])
            try:
                verify_proof(
                    attempt,
                    outcome,
                    bytes.fromhex(signature),
                    Ed25519PublicKey.from_public_bytes(
                        bytes.fromhex(attempt["intent"]["provider_key"])
                    ),
                )
            except Exception as exc:
                raise RecoveryRefused("invalid terminal proof") from exc
            if row["state"] == "settled":
                if (row["outcome"], row["signature"]) != (outcome, signature):
                    raise RecoveryRefused("contradictory terminal proof")
                return
            db.execute(
                "UPDATE attempts SET state='settled',outcome=?,signature=? WHERE org=? AND ticket=?",
                (outcome, signature, self.org, ticket),
            )

    def ticket_for(self, operation):
        """Operator diagnostic only. This lookup creates no admission."""
        with self._transaction() as db:
            row = db.execute(
                "SELECT ticket FROM attempts WHERE org=? AND operation=?", (self.org, operation)
            ).fetchone()
            return row["ticket"] if row else None
