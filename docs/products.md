# Products

Each product is sold and enabled separately (an API key lists the products it may call). Missions are shared
by the first three products. Full route list: [API reference](api-reference.md).

## Agent Coverage — "Did the agent really do every item?"

Compares the mission's item list with observer proofs. Returns raw and weighted coverage as exact fractions,
missing items, items claimed without proof (`overclaimed_items`), critical items without proof, observed
failures and conflicting proofs.
Routes: `POST /v1/jobs`, `POST /v1/events`, `GET /v1/coverage/jobs/{id}`, `…/missing`, `…/discrepancies`.

## Agent Contract — "Does the result meet what we agreed before the work started?"

A contract fixed before execution: `minimum_coverage`, `maximum_cost_micros`, `deadline_seconds`,
`output_format`, `human_review`, and the certification mode (`exhaustive` by default, `statistical` only on
explicit consent — see [Certification](certification.md)). Returns `accept` / `reject` / `unknown` with
violations, and on closure a sealed, replayable decision.
Routes: `POST /v1/contracts`, `GET /v1/contracts/{id}/report`, `…/violations`, `POST …/validate`,
`POST /v1/contracts/{id}/audit/start`, `GET /v1/contracts/{id}/audit`.

## Agent Economics — "What did it cost, per validated result?"

Charges by category, model and attempt, `estimated` vs `billed`, failed attempts, budget status, cost per
validated item (exact fraction) and cross-mission comparison and forecast. A charge is never counted twice.
Routes: `POST /v1/economics/budgets`, `GET /v1/economics/jobs/{id}`, `GET /v1/economics/compare`,
`GET /v1/economics/forecast`.

## FailureBank — "Has this failure happened before, and what fixed it?"

Records failures (task, environment, model, method, cause), attested resolutions (method + SHA-256 of the
fix), search within a compatible environment, failure statistics and attempt cohorts.
Routes under `/v1/failures`.

An organization with 20,000 recorded failures or more runs one search at a time: a second one answers 429 `rate_limited`
with `Retry-After: 1`. Smaller ones are not concerned.

## Dataset Passport — "Is this exactly the dataset we validated?"

Server-computed fingerprints (SHA-256 and Merkle root over fixed-size blocks, RFC 6962 hashing), licence and
personal-data declarations, versions with their transformation, lineage, verification of content or of a
single block. Routes under `/v1/datasets`.

## Agent Transfer — "Can another agent safely resume this mission?"

A portable manifest of the goal, task dependencies, completed tasks and artifact digests. The server
recomputes which tasks are ready instead of trusting the sender; import verifies artifact bytes;
revalidation requires verified bytes and declared deterministic versions on both sides.
Routes under `/v1/transfers`.

## Experiment Vault — "Did this experiment reproduce within tolerance?"

Experiment manifests, artifact digests, metric series and paired comparisons against a reference within
declared absolute/relative tolerances. Routes under `/v1/experiments`.

## Knowledge Expiration — "Is the fact my agent relies on still valid?"

Sources with a version, a time to live, refresh, invalidation, history and point-in-time status (`as-of`),
plus the list of expired sources. Routes under `/v1/knowledge`.

## Agent Trust

Not a separate API: closed missions produce a certificate combining the checks above, and a signed export
(see [Certification](certification.md)).
