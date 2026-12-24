# Response to the Codex analysis (ais-labo, fff3e8b), 24 December 2026

Codex could not run the Python tests (no `alembic`, no `TEST_DATABASE_URL`) nor any API, browser or MCP
journey. This file says what was done about each point, with the check that proves it, and what stays
outside the reach of this repository. No new concept was added; no exploratory research was run.

## Test environment and end-to-end runs

| Check | How to rerun | Result on 24 December |
|---|---|---|
| Whole Python suite on Linux against PostgreSQL (unit, API, isolation, SDK Python, MCP tools) | `python scripts/test_postgres.py` (Docker only; disposable database, random password, everything removed after) | 4 shards, 1 162 passed, 34 skipped for Windows-only or reference-machine reasons, 0 failed |
| Clean install from an archive of the repository | `uv run --locked --no-dev --extra topology python start_local.py` | Works from nothing: database, migrations, signing key, API, portal, laboratory engines |
| API and portal smoke test | `python scripts/smoke.py --api … --portal …` | 18/18 |
| Every API product: replay, 401, 403, 409 | `node apps/dashboard/e2e/commercial.mjs` | 233 operations, exit 0 |
| Console through the portal, against PostgreSQL | `python apps/dashboard/e2e/e2e_api.py` | 25/25 |
| Every public page and laboratory page in Chrome, light and dark, 390 to 1440 px, plus visitor journeys | `node apps/dashboard/e2e/lab.mjs …` with `JOURNEYS=1` | 81 pages and 10 journeys, 0 problems |
| Verify mission run from the portal with the visitor's own keys, in Chrome | `node apps/dashboard/e2e/playground.mjs` | 7/7: refusal without solo shown, accept, certificate signed and current |
| SDK TypeScript, portal unit tests | `npm test` in `sdk/typescript` and `apps/dashboard` | 14/14, 20/20 |
| Free deployment rehearsal with the production images | `python scripts/deploy_rehearsal.py` | 12/12, smoke included, certificates valid across a container recreated from nothing |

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

## Points that need something outside this repository

These are true limits, kept in the product's own documentation. Each needs a party that is not in the
repository: no code change here can prove them, and simulating them would present a simulation as a result.

| Point from the report | What is needed |
|---|---|
| Verify (concept 01): effect after a provider crash | A cooperating provider that signs its own ledger. The protocol and a signed local provider run in `demos/proof_of_actions.py` and `integrations/verify/cooperative.py`; a real provider is needed to go further. |
| Audit, Signal (03): push instead of polling | A deployment that needs push; polling is what is offered. |
| Transfer: hidden dependencies at the consumer | The consumer's real environment. |
| Sync: epochs at the worker | Sync issues epochs and refuses stale ones on its own API; a worker writing to its own disk must check them. The SDK passes them (`sync_release`). AIS cannot lock a disk it does not own. |
| Independence: hidden common origin | Provenance attested by external systems. The decision says `scope: disjoint_on_recorded_origins`. |
| Topology: real costs and durations | The operator's measured inputs. The solver is installed with the `topology` extra (Docker profile `topology`, clean install, `render.yaml`). |
| Concepts 07, 12, 13, 15, 20: between organisations or regions | Real partner organisations or regions. |
| Concepts 08, 10, 14, 16, 17, 18 | Sensors, a large model, real people and queues, isolated executors, a hosting provider's inventory. |
| Concept 21: an executor not bound to the permit | `Autonomy.execute` in the SDK redeems the permit for the exact bytes before the effect; an executor that does not call it is not bound, and the documentation says so. |
| Concept 22, latent interoperability | Stays experimental: no gain shown on six pairs. Not offered as a product feature. |
| Public service | Legal entity for the terms and privacy pages, a payment provider (the payment flow is a local simulator), a mailer, a third-party security audit. |
