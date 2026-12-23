# Redundancies to pool (T88, Claude)

Method: an inventory of the helpers and mechanisms implemented more than once in `backend/` and
`sdk/python`. Each row is graded by its risk: whether the copies disagree, and whether merging
them would change any stored bytes. Rule: no change to a digest or a contract that is already
in production. Merging is done with byte-identical results, or by adding a new versioned name.

| # | Redundancy | Copies | Real risk | Action | Owner |
|---|---|---|---|---|---|
| R1 | Canonical-JSON digest | `engines/flow.py`, `modules/certification.py`, `qualification.py`, and `sort_keys=True` in 10 files (`history`, `audit_family`, `sync`, `transfer`, `runtime`, `agent_economics`, `topology`, …) | **The copies disagree.** `certification` uses `ensure_ascii=False`, while the others escape non-ASCII. Only `qualification` refuses NaN (`allow_nan=False`). The same value can therefore have two different digests, and a NaN can be hashed as non-JSON. | Add `backend/canonical.py` with two named functions that keep today's bytes exactly: `ascii_v1` (with NaN refused) and `utf8_v1`. Move each call site to the function that matches its current bytes. Byte-equality test on a corpus that includes non-ASCII and floats. A future single format would be RFC 8785 (JCS), as a new version only. | Codex1 |
| R2 | Database clock in µs | `clock_timestamp()` read in 18 modules (`flow.now_us`, `pulse.time_us`, `billing`, `sync`, …) | Low. The SQL is identical, but each module also has its own conversion. | A single `core.db_now_us(ctx)` and `core.to_us(dt)`. | Codex1 |
| R3 | Binomial intervals | `failures.wilson` (approximate, labelled `approximate_fixed_sample_only`) and `pulse_trial.clopper_pearson` / `anytime_interval` (exact and anytime-valid) | Wilson is under-conservative near 0 and 1, and FailureBank shows it. | Keep Wilson for compatibility. FailureBank adds the exact and anytime bounds from `pulse_trial`, so the statistics engine exists only once. | Codex2 |
| R4 | Leases and fencing | Sync (reservations, epoch +1 on renewal), Flow (fixed-epoch lease, standbys), preview_grants, exchange, discovery | Different semantics that Codex2 **proved** cannot be unified (unification.md). | No merge. Document a shared vocabulary (epoch, lease, fence) and the differences. The T83 read-only projection is the only bridge. | Claude (done) |
| R5 | Advisory envelope (`can_execute: false`, `counts_as_verified: false`, assumptions) | collective, prediction, psychometrics, allocation, mission, discovery, topology | Field names differ from module to module, and a client could miss an `advisory` flag. | One Pydantic `Advice` schema (model, assumptions, guarantees, `can_execute=false`) composed into the responses without renaming existing fields. OpenAPI test: every advisory route carries it. | Codex1 |
| R6 | Topological sort | `independence`, `topology`, `transfers` | None: all three use the standard `graphlib`. | Nothing to do. | — |

## Order

R1 first: it is the only row where the copies already disagree, and it touches the integrity of
receipts. Then R5 (client safety), then R3, then R2.

## Measure

Each merge is accepted only with:
- (a) byte-identical results on the existing tests and on a dedicated corpus;
- (b) no regression in the targeted suite;
- (c) a reduction in lines.

Never merge for its own sake.

## Status at T97

R1 is done: `backend/canonical.py`, with unchanged bytes. R3 is done: FailureBank returns exact fixed-sample and
anytime bounds next to Wilson. R5 is reduced: shared analysis answers now carry `can_execute: false`,
including stored ones. Field names still differ elsewhere. R2 is open.
