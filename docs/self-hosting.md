# Self-hosting

## Components

| Component | Technology | Notes |
|---|---|---|
| API | Python 3.13, FastAPI, SQLAlchemy | stateless; migrations (Alembic) run at start |
| Database | PostgreSQL 17 | [Row-level security on eight data tables](concepts.md#tenancy). Use an application role without superuser or `BYPASSRLS` privileges. Account access uses application authorization. |
| Developer portal | Next.js 16 (Node 24), standalone build | server-side only; talks to the API |

## Configuration

| Variable | Service | Purpose |
|---|---|---|
| `DATABASE_URL` | API | `postgresql+psycopg://…` (or `AIS_DB_PASSWORD` with the bundled Compose file) |
| `AIS_DB_PASSWORD_FILE`, `AIS_DB_USER`, `AIS_DB_HOST` | API container | password read from a file, login (`suite`) and host (`db`), without `DATABASE_URL` |
| `AIS_MIGRATE` | API container | `0` starts without migrations, for a login that cannot run them (default `1`) |
| `AIS_WORKERS` | API container | processes, default 1; each holds up to 15 database connections |
| `AIS_CA_FILE` | Python SDK, MCP server | certificate of a private authority, the only one then trusted |
| `AIS_DEV_MODE` | API | `1` returns one-time tokens in responses. **Development only.** |
| `AIS_SESSION_TTL_HOURS` | API | session lifetime, default 168 |
| `AIS_PLANS_FILE` | API | JSON plan catalogue replacing the defaults (prices, quotas, products) |
| `AIS_SIGNING_KEY_DIR` | API | **recommended** — absolute, private directory holding the platform issuer's Ed25519 private keys; public keys and their state live in PostgreSQL and every organization trusts the active key automatically |
| `AIS_SIGNING_RING` | API | issuer key ring name, default `platform` |
| `AIS_SIGNING_KEY_FILE`, `AIS_CERTIFICATE_TRUST_FILE` | API | legacy static mode: one PEM key and a JSON trust registry file edited by hand per organization |
| `AIS_AUTH_PEER_PER_10S`, `AIS_AUTH_TOTAL_PER_10S` | API | signup, login, verify-email and password attempts per 10 s per client address and in total (defaults 64 / 128), checked before the body is read; over the limit: 429 `auth_rate_limited` with `Retry-After: 10` |
| `FORWARDED_ALLOW_IPS` | API | addresses or networks whose `X-Forwarded-For` is trusted (Uvicorn; default `127.0.0.1,::1`). Behind a reverse proxy, set it to the proxy's address, otherwise every client shares the proxy's bucket |
| `AIS_RATE_KEY_PER_SECOND`, `AIS_RATE_ORG_PER_SECOND` | API | requests per second per API key / per organization; `0` (default) disables; over the limit: 429 `rate_limited` with `Retry-After: 1` |
| `SUITE_TRACE_CONSOLE` | API | `1` prints OpenTelemetry spans to the console |
| `SUITE_METRICS_CONSOLE` | API | `1` periodically exports the OpenTelemetry HTTP request-duration histogram in seconds to the console (off by default); dimensions are method, route template and response status |
| `AIS_API_URL` | portal | API base URL, e.g. `http://api:8000` |
| `AIS_PORTAL_INSECURE_COOKIES` | portal | `1` drops the `Secure` cookie flag — plain-HTTP loopback only |

Without an issuer configuration, certificate export answers 503; everything else works. With
`AIS_SIGNING_KEY_DIR`, create the first key once with `python -m backend.admin signing-key init`; rotate with
`signing-key rotate` (the previous key is retired: certificates it signed stay valid) and withdraw a
compromised key with `signing-key revoke <kid>` (its certificates verify as revoked).

The key directory must be readable only by the API's account. On Linux the server refuses a directory with
group or other permissions (`0700` is expected; the container image creates `/srv/keys` that way). On
Windows that mode check does not apply: restrict the folder with NTFS permissions yourself, for example

```powershell
icacls C:\ais\keys /inheritance:r /grant:r "${env:USERNAME}:(OI)(CI)F"
```

## Local start without Docker

From the source archive with the portal, with uv and Node.js 24:

```powershell
uv run --locked --no-dev --extra topology python start_local.py
```

It installs a private PostgreSQL 17 under `.local/`, builds the portal, creates a demo organization and serves
the portal on `http://127.0.0.1:3000` and the API on `http://127.0.0.1:8010`. Ctrl+C stops everything and keeps
the data. Evaluation only: development tokens and simulated payments.

## Local stack

```powershell
$env:AIS_POSTGRES_PASSWORD = "<random>"; $env:AIS_DB_PASSWORD = "<another random>"
docker compose --profile dashboard up --build --wait
docker compose exec api python -m backend.admin signing-key init
```

Run the second command once: it creates the certificate signing key in the `signing-keys` volume. Until then,
certificate requests answer 503.

API on `http://127.0.0.1:8000` (OpenAPI at `/docs`), portal on `http://127.0.0.1:3000`.

### Upgrading the bundled database

Up to 23 December 2026 the Compose file used the Debian `postgres:17` image and the `suite-data` volume. It now
builds a patched Alpine image (`Dockerfile.pilot-db`, no root) with its own volume, `suite-data-alpine`: text
ordering differs between the two systems, so one must not open the files of the other. The old volume is left
untouched, and the new database starts empty. To keep your data, dump it with the **old** Compose file before
updating, then restore it before the API creates its own tables:

```sh
docker compose exec -T db pg_dump -U postgres -Fc suite > suite.dump   # old files
docker compose down                                                    # keeps the volumes
# update the files, then:
docker compose up --build --wait db
docker compose exec -T db pg_restore -U postgres -d suite < suite.dump
docker compose --profile dashboard up --build --wait
```

In PowerShell, use `cmd /c "docker compose exec -T db pg_dump -U postgres -Fc suite > suite.dump"`: older PowerShell
versions damage binary output.

## Private pilot

TLS proxy, several API processes, separate database accounts, encrypted backups restored to prove them, metrics,
alerts, limits: see [pilot.md](pilot.md) and [runbook.md](runbook.md). Prefer it to the preproduction overlay below.

## Preproduction

TLS reverse proxy, no development tokens, Secure cookies, 24 h sessions, mounted plan catalogue and a smoke
test: see [`infrastructure/preprod/README.md`](../infrastructure/preprod/README.md).

### Separate migration and runtime credentials

For an operator-managed database, create a dedicated PostgreSQL login before starting the API.
Use a database administrator to create the role and set its password interactively:

```sql
CREATE ROLE ais_runtime LOGIN NOSUPERUSER NOBYPASSRLS NOINHERIT NOCREATEDB NOCREATEROLE NOREPLICATION;
\password ais_runtime
```

Give this role CONNECT on the application database and USAGE on its public schema only.
Keep ownership of the schema objects with the migrator. With the migrator's DATABASE_URL configured,
run the following from the server source directory:

```sh
python -m alembic upgrade head
python -m backend.admin grant-runtime ais_runtime
```

Set DATABASE_URL to the dedicated runtime login and start the API directly:

```sh
python -m uvicorn backend.main:app --host 127.0.0.1 --no-access-log
```

The grant command checks schema revision 0009, role attributes, membership and elevated table privileges.
It grants the account and API operations used by this revision, with append-only event tables and read-only
issuer and migration metadata. The runtime cannot modify the economic journal through ordinary SQL.
Run migrations, key rotation and signing-key administration with the operator credentials. Review the
grant list on a schema upgrade. The default development Compose setup still uses its migration login.

## Operator commands

```powershell
python -m backend.admin verify-email user@example.com     # marks the address verified (no mail provider yet)
python -m backend.admin signing-key init|rotate|revoke <kid>  # certificate issuer keys
python -m backend.admin trust-export org_xxxxxxxx          # trust registry for offline verifiers
python -m backend.admin invitation-code user@example.com org_xxxxxxxx  # delivers a pending invitation
python -m backend.admin reset-password user@example.com   # temporary password, closes every session
python -m backend.admin migrate --runtime ais_runtime     # tables, then the rights of the API's login
python -m backend.admin set-plan org_xxxxxxxx team         # after an offline agreement
python -m backend.admin issue <org> <role> <products...>   # API key without the portal (shown once)
```

## Before production

The [private pilot](pilot.md) covers backups, monitoring, secrets as files and procedures on one machine.
Not provided: mail delivery, payment provider, managed secret storage, high availability, an independent security
audit, a reviewed licence inventory for distribution (see `third-party-licenses/`).
