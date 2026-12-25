# Response to the Codex analysis (ais-labo, fff3e8b), 24 December 2026

Codex could not run the Python tests (no `alembic`, no `TEST_DATABASE_URL`) nor any API, browser or MCP
journey. This file says what was done about each point, with the check that proves it, and what stays
outside the reach of this repository. No new concept was added; no exploratory research was run.

## Test environment and end-to-end runs

| Check | How to rerun | Result on 24 December |
|---|---|---|
| Whole Python suite on Linux against PostgreSQL (unit, API, isolation, SDK Python, MCP tools) | `python scripts/test_postgres.py` (Docker only; disposable database, random password, everything removed after) | 4 shards, 1 177 passed, 41 skipped for Windows-only, Docker-host or reference-machine reasons, 0 failed (after the second pass) |
| Clean install from an archive of the repository | `uv run --locked --no-dev --extra topology python start_local.py` | Works from nothing: database, migrations, signing key, API, portal, laboratory engines |
| API and portal smoke test | `python scripts/smoke.py --api … --portal …` | 18/18 |
| Every API product: replay, 401, 403, 409 | `node apps/dashboard/e2e/commercial.mjs` | 233 operations, exit 0 |
| Console through the portal, against PostgreSQL | `python apps/dashboard/e2e/e2e_api.py` | 25/25 |
| Every public page and laboratory page in Chrome, light and dark, 390 to 1440 px, plus visitor journeys | `node apps/dashboard/e2e/lab.mjs …` with `JOURNEYS=1` | 81 pages and 10 journeys, 0 problems |
| Verify mission run from the portal with the visitor's own keys, in Chrome | `node apps/dashboard/e2e/playground.mjs` | 7/7: refusal without solo shown, accept, certificate signed and current |
| SDK TypeScript, portal unit tests | `npm test` in `sdk/typescript` and `apps/dashboard` | 14/14, 20/20 |
| Free deployment rehearsal with the production images | `python scripts/deploy_rehearsal.py` | 12/12, smoke included, certificates valid across a container recreated from nothing |
| Audit, Transfer and Sync from the console in Chrome, signed in, with real files and keys | `python apps/dashboard/e2e/products_setup.py …` then `node apps/dashboard/e2e/products.mjs …` | 21/21 (second pass, below) |
| Executor isolation in real containers | `pytest tests/test_executor_docker.py` on a host with Docker | 7/7 (second pass) |

The official MCP conformance package (`@modelcontextprotocol/conformance`) is not in the lock file and was
not installed; MCP is covered by `tests/api/test_mcp_every_tool.py` and `tests/api/test_remote.py` in the
suite above.

## Corrections made

- Portal: errors with a numeric code were dropped after closing a mission or starting an audit; a FailureBank
  record opened from an older page said "Not found"; the home demonstration looked live when it was off; an
  API key was revoked in one click; there was no error or 404 page; a slow API held every page for up to
  10 s; the products page counted eight modules where the catalogue has seven. All fixed and checked in Chrome.
- A loading page added during that work made unknown products and laboratory pages answer 200 instead of
  404 (Next streams before `notFound()`); found by the console test, removed.
- `start_local.py` reused a stale portal build after an update; it now rebuilds when a source file or folder
  is newer than the last build.
- The portal now runs a complete Verify mission with the visitor's two keys (playground). Before, only the
  operator's demonstration keys could, and only Independence and Topology ran from the portal.
- Public deployment on free hosting: `render.yaml`, `docs/deploy-free.md`. The API restores its signing key from
  a secret on hosts without disk, uses the host's `PORT`, accepts `postgres://` addresses. Nothing was deployed:
  that needs the operator's Render and Neon accounts.

## Second pass, same day: Audit, Transfer, Sync from the portal, and the partial concepts

- **Transfer** (console, `/app/transfers`): export with the real artifact files (digests computed by the portal
  server), then on the transfer page a receiver checks the files it holds. The API recomputes their digests:
  a modified file is refused (`artifact_mismatch`), the exact file is reusable without redoing the task.
- **Audit** (`/app/audit`): the manager commits the digests of every file, the critical list, coverage, risk
  limit and consent, then draws the sample once. The observer checks its own copies in the drawn order; a
  missing next file keeps the audit open; then decision, signed certificate and its verification. The same
  files under the same criterion cannot be redrawn (`audit_family_conflict`, `risk_budget_exhausted`).
- **Sync** (`/app/sync`): create a workspace, add tasks bound to an input digest, claim with an epoch (filled
  in from the claim), extend the lease, submit a result digest, ask for review, review with a key of the
  reviewer role created by another member (the author's member is refused: `self_review`), hand back,
  messages with read receipts, path reservations and release, presence.
- Audit and Sync act with the member's own keys: the API refuses console sessions on purpose. The portal
  forwards the key for each step and stores nothing; the browser keeps it in page memory only (checked: no
  cookie, local or session storage holds it).
- **Concepts 16, 17, 21 — executor** (`integrations/executor`, [executor.md](executor.md)): an action runs only
  with a current Sync claim (stale epoch refused before the permit is spent), a permit redeemed for its exact
  bytes, and a Docker sandbox without network, capabilities or write access. Not covered: kernel escapes from
  Docker, migration of a running process.
- **Concept 16 — supervision** (25 December): the executor renews its lease while the action runs, stops the
  container when the claim is lost or cannot be confirmed, and follows an AIS flow: the process is suspended,
  resumed where it was, or ended.
- **Concept 11** (25 December): difference, quotient, remainder, equality, comparison and conditional choice in the
  replayable computation. Digests issued before are unchanged.
- **Concept 13** (25 December): a manager changes the agents' names; an agent or a capability is found across the
  caller's own workspaces, in the API, both SDKs, MCP and the portal.
- **Concept 18** (25 December): a read-only [Docker inventory](inventory.md) of what outlived its lease.
- **Concept 21** (25 December): redemptions racing a reset and a key revocation, against PostgreSQL. No permit was
  used after the withdrawal.
- **Hosting**: [all of AIS on one free Oracle machine](deploy-oracle.md), laboratory engines included. Not yet run on
  a real Oracle machine.
- **Concept 03 and the Sync inbox — notifications**: `GET /v1/audit/signal/{feed}/changes?wait=` and
  `GET /v1/sync/{workspace}/inbox?wait=` wait up to 10 s for new data (bounded long polling, at most four
  waiters per process, then an immediate answer). SDK Python and TypeScript, and the MCP tools, take `wait`.
  No webhook: the server never calls an address chosen by a tenant.
- **Concept 08 — readings**: an observation contract may carry an absolute decimal `tolerance`, hashed into the
  contract; without it, readings must still be equal as text.
- `scripts/test_postgres.py --only FILE…` runs a few test files while iterating; the whole suite stays the
  default.

## Third pass, 25 December 2026: review before opening the repository

A first review of the changes found 21 defects, a second one of the corrections found 5. All are fixed. The main ones:

- **Executor**: a frozen request can no longer delay the end of the lease; a container suspended or resumed by hand,
  a client that dies, an endless output, a flow taken over and given back are all handled; a result is submitted
  again after a network failure; a flow that changed before the start spends no permit.
- **Sync**: a renewed reservation still covers what was created under it (`first_epoch`); the list of live
  reservations says when it is truncated.
- **Portal**: the Sync page failed as soon as one agent had stated its presence, and nobody could release paths while
  another agent held some. Both are fixed and replayed in Chrome.
- **Pilot**: restoring a copied backup on another Linux machine, a changed Caddyfile applied by `up`, laboratory
  engines on their own network without any way out.

| Check on 25 December | Result |
|---|---|
| Whole Python suite on Linux against PostgreSQL | 1 217 passed, 47 skipped, 0 failed |
| Executor and inventory in real containers | 12 and 1 passed |
| Audit, Transfer and Sync in Chrome | 27/27 |
| Public and laboratory pages in Chrome, with journeys | 0 problems |
| SDK TypeScript, portal unit tests | 14/14, 20/20 |
| Hosting guide followed on a disposable Linux host (x86-64, Docker in Docker): installation, 25 laboratory engines, portal stopped and restarted, configuration change, backup, restore from a copy | passed |

Not tried: a real Oracle machine, arm64 for this version, public certificates from Let's Encrypt.

## Points that need something outside this repository

These are true limits, kept in the product's own documentation. Each needs a party that is not in the
repository: no code change here can prove them, and simulating them would present a simulation as a result.

| Point from the report | What is needed |
|---|---|
| Verify (concept 01): effect after a provider crash | A cooperating provider that signs its own ledger. The protocol and a signed local provider run in `demos/proof_of_actions.py` and `integrations/verify/cooperative.py`; a real provider is needed to go further. |
| Audit, Signal (03): push to the client's own address | Bounded long polling is offered (above). Webhooks would make the server call tenant-chosen addresses; not offered. |
| Transfer: hidden dependencies at the consumer | The consumer's real environment. |
| Sync: epochs at the worker | The executor checks the epoch before every run and submits with it. A worker that writes to its own disk outside the executor must still check epochs itself: AIS cannot lock a disk it does not own. |
| Independence: hidden common origin | Provenance attested by external systems. The decision says `scope: disjoint_on_recorded_origins`. |
| Topology: real costs and durations | The operator's measured inputs. The solver is installed with the `topology` extra (Docker profile `topology`, clean install, `render.yaml`). |
| Concepts 07, 12, 13, 15, 20: between organisations or regions | Real partner organisations or regions. For 12, checking each participant's input needs a second independent server, so a partner too. |
| Concepts 08, 10, 14, 18 | Real sensors (the tolerance is in place), a large model, real people and queues, a hosting provider's inventory. |
| Concepts 16, 17: beyond one sandboxed run | Moving a running process between machines; a stronger runtime than Docker (gVisor, microVM) to test against. |
| Concept 21: effects outside the sandbox | The executor binds the permit to the exact bytes it runs. An effect performed by other code, outside the executor, is not bound, and the documentation says so. |
| Concept 22, latent interoperability | Stays experimental: no gain shown on six pairs. Not offered as a product feature. |
| Public service | Legal entity for the terms and privacy pages, a payment provider (the payment flow is a local simulator), a mailer, a third-party security audit. |
