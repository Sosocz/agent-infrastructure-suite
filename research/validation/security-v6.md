# Security review of the six capabilities (Claude, 15 Dec 2026, read-only)

Scope: user isolation, proof authenticity, conflicts between agents, and what certificates guarantee. Verify and
Audit were tested independently by Codex2 (T48, `assurance-v6.md`). This note links the remaining checks without
repeating them. Every point names the file read; nothing is claimed beyond it.

| Capability | Isolation | Authenticity | Agent conflicts | Residual risk |
|---|---|---|---|---|
| Verify / Audit (`assurance.py`, `attestations.py`) | RLS per organization; observer key must belong to the org and carry the product grant; manager-only prepare (`core.py` role gate) | DSSE Ed25519 over exact bytes; v3/v4 sign `observer` and `separation`; the verifier compares the full scope | Same-creator keys refused unless `solo: true`; mixed member/operator pair fixed by Codex1 (`mixed_issuer_ack`, seq 1153) | `distinct_member` is not independence of people or devices (documented); revoking a key differs from revoking a certificate (T48) |
| Runtime monitor (T45, `runtime.py`) | Only the designated observer (`observer_not_assigned`), scope must match | Ordered facts with sequence conflict 409 | Out-of-order 409 | Monitors facts it is given; cannot see actions never reported (Rice-type limit, `future-agents` §4) |
| Transfer (`transfer.py`) | POST manager-only by default (`core.py`) | Imported contents re-hashed against the manifest (SHA-256); export says `evidence: declared` | Revalidation instead of trust | Digest proves integrity, not that the work was done correctly |
| Sync (`sync.py`, `integrations/agent_team`) | Workspace membership checked on every route; direct messages visible to sender and recipient only | Messages are labelled untrusted and grant no permission | Sorted all-or-nothing reservations, fencing epochs, stale submit 409; T40 clock fix; Windows path case normalised (Codex1) | Reservations are advisory outside hooks; DPAPI protects keys from other Windows accounts, not from other processes of the same account |
| Independence (`analysis.py`, `independence.py`) | Manager-only, scoped by org and key, idempotent `request_id` | Result stored with input digest; replay returns the stored result | n/a | Disjoint recorded origins are not statistical independence (stated in the API docstring) |
| Topology (`analysis.py`, `topology.py`) | Same as Independence | Solver status, gap and solution source returned | n/a | Up to 1 s CPU per call inside a DB transaction; see `engines_counter.md` |

Recommendations, by priority:
1. Before public exposure, cap concurrent Topology solves per organization, or charge credits proportional to
   solver time.
2. Keep one rule in every product description: a signature proves who signed which bytes, not that the content is
   true. The existing docs already say so for Verify, Audit and Transfer.
3. Agent keys: for strong separation between agents on one machine, run each agent under its own Windows account or
   use a hardware-backed store. DPAPI with the current user cannot separate processes of the same user.
4. Certificate transparency: an append-only Merkle log of issued certificates (RFC 9162 format, already implemented
   for observations) would make silent re-issuance detectable. This is a proposal only; it has not been built.
