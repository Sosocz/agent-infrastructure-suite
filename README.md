# Agent Infrastructure Suite

API and MCP infrastructure for agents that need to verify, coordinate, transfer and optimize work across
providers. Exact checks are the default. Statistical certification requires an accepted risk limit before
execution.

The six independently accessible product capabilities are Verify, Audit, Transfer, Sync, Independence and
Topology. Each has a product-scoped API key and MCP tools. The eight original module APIs remain available:

**Status: pre-release.** Runs locally against PostgreSQL. Local API, MCP and Compose profiles have been exercised
with disposable tenants. The source is public to read; no licence to reuse it is granted yet ([terms](LICENSE.md)).
No payment or mail provider is connected. Read [the documentation](docs/README.md) first.
AI clients start with the [MCP quickstart](docs/mcp.md). For a crash and recovery walkthrough using separate
processes and a simulated provider, see the [booking demo](demos/README.md).

| Product | API under `/v1` | Answers |
|---|---|---|
| Agent Coverage | `jobs`, `events`, `coverage` | Did the agent really do every item? (proofs vs claims, critical items) |
| Agent Contract | `contracts` | Does the result meet the contract fixed beforehand? (exhaustive or statistical certification) |
| Agent Economics | `economics` | What did it cost per validated result? (estimated vs billed, no double count) |
| FailureBank | `failures` | Has this failure happened before, and which attested fix worked? |
| Dataset Passport | `datasets` | Is this exactly the dataset we validated? (SHA-256, Merkle root, lineage) |
| Agent Transfer | `transfers` | Can another agent resume this mission safely? (plan recomputed, artifacts verified) |
| Experiment Vault | `experiments` | Did the experiment reproduce within tolerance? |
| Knowledge Expiration | `knowledge` | Is the fact the agent relies on still valid? |

Agent Trust combines them into signed certificates (DSSE, Ed25519) verifiable offline.

## Repository

| Path | Content |
|---|---|
| `backend/` | FastAPI application, accounts, billing preview, product modules, engines (`backend/engines/`) |
| `infrastructure/` | Alembic migrations, PostgreSQL init, preproduction overlay |
| `apps/dashboard/` | Developer portal (sign-up, keys, members, usage, product consoles) |
| `sdk/python`, `sdk/typescript` | Clients; the Python SDK also ships the MCP server |
| `schemas/` | OpenAPI and event schemas (generated: `python -m scripts.schemas`) |
| `docs/` | English documentation; `docs/internal/` holds internal audit notes |
| `research/` | R1–R15 research, independent oracles and counter-expertise (French) |
| `coord/` | Coordination between the development agents |

## Run the tests

Python 3.13, uv, Node 24, PostgreSQL 17 with an application role without superuser or `BYPASSRLS`, and a test
database whose name ends in `_test` (URL in `TEST_DATABASE_URL`, never committed).
Set `TEST_ADMIN_DATABASE_URL` to an administrator of that same disposable database for the restricted-login tests.
The optional MCP SDK v2 profile needs a separate interpreter selected with `AIS_TEST_V2_PYTHON`.

The [independent local quality tools](quality/README.md) add schema-generated API tests, MCP Inspector,
property checks, SMT arithmetic validation and dependency vulnerability scanning with separate locks.

```powershell
uv sync --locked --extra topology --extra observer --extra remote
npm ci
$env:DATABASE_URL = $env:TEST_DATABASE_URL
uv run --frozen alembic upgrade head
uv run --frozen python -m pytest -p no:cacheprovider tests sdk/python/tests
npm run test -w sdk/typescript
npm run build -w apps/dashboard; uv run --frozen python apps/dashboard/e2e/e2e_api.py
```

## Run locally

```powershell
uv run --frozen uvicorn backend.main:app --host 127.0.0.1    # API, OpenAPI at /docs
$env:AIS_API_URL = "http://127.0.0.1:8000"; $env:AIS_PORTAL_INSECURE_COOKIES = "1"; npm run dev -w apps/dashboard
```

Compose and preproduction: [docs/self-hosting.md](docs/self-hosting.md). Free public deployment (Render and Neon): [docs/deploy-free.md](docs/deploy-free.md). Whole test suite against PostgreSQL in one command: `python scripts/test_postgres.py`.

## Limits

- A key holder with the observer role can attest wrong data: the suite proves *who attested what, when*,
  not that the observation itself is correct.
- Statistical certification bounds the risk of a false coverage claim; it is not a proof that every item was
  done. Critical items are always checked individually.
- The five secondary products are tested locally on synthetic data. Imported transfers stay declarative; a
  numeric comparison does not prove the whole system is reproducible.
- Licence inventory: `third-party-licenses/` (CycloneDX). Copyleft components must be reviewed before any
  distribution.

Research notes (French): [research/README.md](research/README.md), references: [docs/references.md](docs/references.md).
