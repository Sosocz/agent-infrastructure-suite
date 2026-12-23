# Preproduction environment

A production-like stack on one machine: PostgreSQL 17 with row-level security, the API (migrations run at
start), the developer portal, and a TLS reverse proxy (Caddy, internal CA). Everything binds to the loopback
interface only. This is **not** a production deployment: no real certificate, no mail provider, no payment
provider, secrets in a local `.env` file.

## Differences from the local stack

| | local (`docker compose --profile dashboard up`) | preprod (this overlay) |
|---|---|---|
| Transport | plain HTTP on 127.0.0.1:8000 / :3000 | HTTPS on 127.0.0.1:443 only (`preprod.localhost`, `api.preprod.localhost`) |
| One-time tokens in API responses | off unless `AIS_DEV_MODE=1` | always off (`AIS_DEV_MODE=0`) |
| Portal cookies | `Secure` disabled (HTTP loopback) | `Secure`, `HttpOnly`, `SameSite=Lax` |
| Session lifetime | 168 h | 24 h (`AIS_SESSION_TTL_HOURS`) |
| Plan catalogue | built-in defaults | `infrastructure/preprod/plans.json` (mounted read-only) |
| Security headers | none | HSTS, nosniff, frame deny, same-origin referrer |
| Rate limits | off | 20 req/s per key, 50 req/s per organization (`AIS_RATE_*`, 0 disables) |
| Account attempts | 256 per client, 512 in total per 10 s | 12 per client address, 40 in total per 10 s (`AIS_AUTH_*`); client address from `X-Forwarded-For` written by Caddy or the portal, trusted only from `AIS_PREPROD_SUBNET` |
| Certificate issuer | not configured (export answers 503) | `AIS_SIGNING_KEY_DIR=/srv/keys` on a private volume; every organization trusts the platform key |
| Mail | — | `AIS_MAIL_BACKEND=disabled`: operator delivers verification |

## Start

The project name `ais-preprod` isolates the database volume and network from the default development project. The explicit project name in each command also overrides a shell setting. If a previous local setup shared the development project, its data stays in the original volumes. Review and back up those volumes separately before any migration. Use different passwords for the two database roles.

```powershell
if (-not (Test-Path -LiteralPath infrastructure/preprod/.env)) {
    Copy-Item infrastructure/preprod/env.example infrastructure/preprod/.env
}
# Fill both passwords before running Compose.
docker compose -f docker-compose.yml -f infrastructure/preprod/compose.preprod.yml --project-name ais-preprod --env-file infrastructure/preprod/.env --profile dashboard --profile preprod up -d --build
```

The API container applies Alembic migrations before it accepts requests. The database role `suite` has no
superuser and no `BYPASSRLS` attribute; every tenant table has `FORCE ROW LEVEL SECURITY`.

Browsers warn about the certificate until Caddy's internal root (in the `caddy-data` volume) is trusted on
the machine. For scripted checks use `--insecure` with the smoke test below.

## Operator tasks (no mail provider yet)

```powershell
# Once, after the first start: create the certificate issuer key (private key stays in the signing-keys volume)
docker compose -f docker-compose.yml -f infrastructure/preprod/compose.preprod.yml --project-name ais-preprod --env-file infrastructure/preprod/.env --profile dashboard --profile preprod exec -T api python -m backend.admin signing-key init
# Trust registry of one organization, for offline verifiers
docker compose -f docker-compose.yml -f infrastructure/preprod/compose.preprod.yml --project-name ais-preprod --env-file infrastructure/preprod/.env --profile dashboard --profile preprod exec -T api python -m backend.admin trust-export org_xxxxxxxx
# Verify a user's email (replaces the verification email)
docker compose -f docker-compose.yml -f infrastructure/preprod/compose.preprod.yml --project-name ais-preprod --env-file infrastructure/preprod/.env --profile dashboard --profile preprod exec -T api python -m backend.admin verify-email user@example.com
# Activate a paid plan after an offline agreement
docker compose -f docker-compose.yml -f infrastructure/preprod/compose.preprod.yml --project-name ais-preprod --env-file infrastructure/preprod/.env --profile dashboard --profile preprod exec -T api python -m backend.admin set-plan org_xxxxxxxx team
```

## Smoke test

```powershell
python scripts/smoke.py --insecure --api https://api.preprod.localhost --portal https://preprod.localhost --verify-cmd "docker compose -f docker-compose.yml -f infrastructure/preprod/compose.preprod.yml --project-name ais-preprod --env-file infrastructure/preprod/.env --profile dashboard --profile preprod exec -T api python -m backend.admin verify-email {email}"
```

It signs up a throwaway `example.test` account, verifies it through the operator command, creates manager /
agent / observer keys, runs one mission through Coverage, Contract and Economics, touches FailureBank,
Dataset Passport and Knowledge Expiration, checks tenant isolation and metering, and loads the public portal
pages. It prints OK/FAIL lines only, never a key, token or password.

## Verification status (15/12)

- `docker compose ... config` validated for both the local and the preprod profiles; only the proxy
  publishes a port (127.0.0.1:443).
- `scripts/smoke.py` passes against the API run directly (uvicorn + PostgreSQL 17), in dev mode and in
  operator-verification mode.
- **Not yet executed under Docker**: Docker Desktop was not running on the development machine
  (see `coord/blockers.md` B4).

## Stop while preserving data and keys

```powershell
docker compose -f docker-compose.yml -f infrastructure/preprod/compose.preprod.yml --project-name ais-preprod --env-file infrastructure/preprod/.env --profile dashboard --profile preprod stop
```

The database, issuer keys and Caddy CA remain in their named volumes. Use the start command above to resume. Back up the database and issuer keys together before any destructive operation.
