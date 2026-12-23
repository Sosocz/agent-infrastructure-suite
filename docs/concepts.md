# Concepts

## Mission

A **mission** (`job`) is a unit of agent work with a fixed list of **items** (invoices to process, files to
migrate, tickets to answer…). Each item has an integer weight. Some items can be declared **critical**: a
critical item must be proved individually, whatever the coverage threshold and whatever the certification
mode.

The item list, the critical list and the **contract** are fixed before the agent starts. They cannot be
edited afterwards; a different scope is a different mission.

## Claims and proofs

Events are recorded on a mission by API keys with a **role**:

| Key role | May record | Counts as |
|---|---|---|
| `agent` | item outcomes (`success`, `failed`, `skipped`, `impossible_for_epoch`) | a **claim** |
| `observer` | item outcomes with a SHA-256 digest of the delivered output; charges (estimated or billed) | a **proof** |
| `reviewer` | the human review required by a contract | a review |
| `manager` | missions, contracts, budgets, closure, certificates | — |
| `reader` | nothing; reads reports | — |

Coverage counts **only proofs**. Claims are kept and compared with proofs: an item the agent claims as done
without a proof is reported as `overclaimed`; a proof that contradicts another proof is a `conflict`. The
process holding the observer key must be independent from the agent (a checker, a test suite, the
downstream system that received the output).
Separate keys make the observer a different principal from the agent; they do not make proofs statistically
independent of each other. Several proofs derived from the same source are one source, not several.

Events are idempotent on `(organization, source, mission, event_id)`. Retrying with the same `event_id`
and the same body is safe; the same `event_id` with a different body is refused.

## Decision

A contract evaluates to `accept`, `reject` or `unknown`:

- `unknown` while the mission is open or while required evidence (billing, review) is pending;
- `reject` with a list of violations: `coverage`, `critical_missing`, `deadline`, `cost` (billed spend over
  the budget), `cost_unconfirmed` (budget rule but spend not fully billed at closure), `review`, `format`,
  `evidence_conflict`, `sample_audit_refuted`, `sample_audit_incomplete`, `job_open`;
- `accept` only when every rule is met on proofs.

A decision on an open mission is provisional except when it can no longer change (deadline passed, billed
spend already above the budget). Closure seals a snapshot; the decision and its digest can be replayed later
(`GET /v1/jobs/{id}/replay`).

## Money

Amounts are integers in **micros** (1 EUR = 1 000 000 micros) to avoid rounding. Each charge says whether it
is `estimated` or `billed`; reports keep both and never add the same charge twice. Cost per validated item
is returned as an exact fraction.

## Tenancy

The API derives the organization from the authenticated key or checks the session's membership in
the requested organization. It sets `suite.org` locally for each data transaction. The setting expires
at commit or rollback, including when a pooled connection moves to another tenant.

PostgreSQL [row-level security](https://www.postgresql.org/docs/17/ddl-rowsecurity.html) applies
to `resources`, `events`, `usage_log`, `usage_counters`, `plan_changes`, `request_rate`, `console_log`
and `sync_events`. These policies require a matching transaction tenant for reads and inserts.
The application role must have neither superuser privileges nor `BYPASSRLS`. Only the trusted backend
should be able to set the tenant on that connection.

Account and credential tables, including `memberships` and `api_keys`, rely on application authorization
and explicit query conditions. For the six product reads in the isolation matrix, a valid key scoped
to another product receives 403. A key with the correct product in a different organization receives 404.
