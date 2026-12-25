# Free public deployment: Render and Neon

This option cannot run the executor, the laboratory engines or an always-on service. To host all of AIS, see
[Oracle Cloud Always Free](deploy-oracle.md).

This puts the API and the portal on the internet at no cost: two free Render web services built from
this repository's Dockerfiles, and a free Neon PostgreSQL database. `render.yaml` holds the services.
Nothing is deployed until the operator creates both accounts and applies the blueprint: these steps need
their own sign-up, and they cost nothing on the free plans.

Rehearsed locally with the same images and settings: `python scripts/deploy_rehearsal.py` (see below).

## What the free plans give, and what that means for AIS

Checked on 24 December 2026; check again before relying on them.

| | Free plan ([Render](https://render.com/docs/free), [Neon](https://neon.com/docs/introduction/plans)) | Consequence |
|---|---|---|
| Render web service | Sleeps after 15 minutes without traffic, about a minute to wake up | The first request after a pause is slow. The portal may show "The API cannot be reached" while the API wakes up: reload. |
| Render instance hours | 750 per workspace and month, counted while a service runs | Two services awake all month need about 1 488 hours: under steady traffic the budget runs out before the month ends. |
| Render disk | None that persists: lost at every restart, redeploy or sleep | Nothing is kept on disk. The signing key comes from a secret (`AIS_SIGNING_KEY_PEM`) at every start. |
| Neon database | 1 GB per project, 100 compute-hours per month, sleeps after 5 minutes | Enough for a pilot. The first query after a pause takes a little longer. |
| Mail | None | Accounts are verified by the operator (`backend.admin verify-email`), or a mailer is configured (below). |

A free deployment is a public demonstration or a small pilot, not a production service: no backup
beyond what Neon keeps, no uptime commitment, one process.

## 1. Neon: the database

1. Create a Neon project in a European region. Keep the default database `neondb` and its owner login
   `neondb_owner`.
2. In the Neon SQL editor, create the runtime login of the API. It owns nothing and cannot bypass row level
   security; pick a fresh random password:

   ```sql
   CREATE ROLE ais_api LOGIN PASSWORD 'choose-a-long-random-password'
     NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
   REVOKE CREATE ON SCHEMA public FROM PUBLIC;
   ```

3. Copy two connection strings from the Neon console, both with `?sslmode=require`: one for `neondb_owner`
   (migrations, on your machine only) and one for `ais_api` (the API). `postgres://` addresses are accepted.

## 2. Your machine: tables and signing key, once

From a checkout of this repository, with the owner address:

```sh
uv sync --locked --no-dev --extra topology
DATABASE_URL='postgres://neondb_owner:...@.../neondb?sslmode=require' \
  uv run python -m backend.admin migrate --runtime ais_api
mkdir -m 700 keys
DATABASE_URL='postgres://neondb_owner:...' AIS_SIGNING_KEY_DIR="$PWD/keys" \
  uv run python -m backend.admin signing-key init
```

`migrate --runtime ais_api` creates the tables and grants the API login exactly what it needs; it refuses a
login that is privileged. `signing-key init` records the public key in the database and writes the private
key in `keys/<kid>.pem`. That file is the certificate signer: keep a copy somewhere safe and offline, and
never commit it. After a schema upgrade, run the same `migrate --runtime ais_api` again before redeploying.

## 3. Render: the two services

1. Push this repository to a Git host Render can read (a private repository is fine), then in Render choose
   **New → Blueprint** and point it at `render.yaml`. It proposes `ais-api` and `ais-portal`, both free.
2. Fill the secrets Render asks for:
   - `ais-api` · `DATABASE_URL`: the `ais_api` address from Neon.
   - `ais-api` · `AIS_SIGNING_KEY_PEM`: the whole content of `keys/<kid>.pem`, header lines included.
   - `ais-portal` · `AIS_API_URL`: the public address of `ais-api`, such as `https://ais-api-xxxx.onrender.com`.
3. Deploy. The API starts without migrating (`AIS_MIGRATE=0`), writes the key owner-only into
   `/tmp/ais-keys`, removes the secret from its own environment and listens on the port Render gives.

Render serves both over HTTPS, so the portal keeps its Secure cookies: never set
`AIS_PORTAL_INSECURE_COOKIES` there.

## 4. Check it from outside

```sh
curl -fsS https://ais-api-xxxx.onrender.com/v1/ready
python scripts/smoke.py --api https://ais-api-xxxx.onrender.com --portal https://ais-portal-xxxx.onrender.com \
  --verify-cmd "env DATABASE_URL=postgres://neondb_owner:... uv run python -m backend.admin verify-email {email}"
```

The smoke test signs up, verifies the address with your operator command, runs a mission on Coverage,
Contract and Economics, checks organisation isolation and metering, and opens the main portal pages.

## Optional settings

| Variable (service) | Effect |
|---|---|
| `AIS_DEMO_MANAGER_KEY`, `AIS_DEMO_OBSERVER_KEY`, `AIS_DEMO_OBSERVER_ID` (portal) | Turn on the live demonstration of the home page, with keys of a demonstration organisation made by two different members. Without them the page says the demonstration is off. |
| `AIS_LAB_URL` (portal) | Live laboratory engines. Needs a third service running `research/next/serve.py`, which uses more of the 750 hours; without it the laboratory pages show their recorded results. |
| `AIS_MAIL_FROM`, `AIS_SMTP_HOST`, `AIS_SMTP_PORT`, `AIS_SMTP_USER`, `AIS_SMTP_PASSWORD_FILE` (API) | Send verification and invitation mail through an SMTP account; the password goes in a Render secret file. |
| `AIS_PLANS_FILE` (API) | Plans and quotas, as in `infrastructure/preprod/plans.json`. |

## What needs the operator, not this repository

- Both accounts (Render, Neon), and a Git host Render can read.
- Legal pages: terms and privacy policy need the operator's legal entity (`/legal/terms` says so).
- Real payments: the payment flow is a local simulator; a payment provider account is needed.
- Mail delivery: an SMTP account.
- A third-party security audit before inviting people who are not part of the pilot.

## Rehearsal on this machine

```sh
docker build --build-arg AIS_PROFILE=topology -t ais-api:free .
docker build -f apps/dashboard/Dockerfile -t ais-portal:free .
docker build -f Dockerfile.pilot-db -t ais-db:test .
python scripts/deploy_rehearsal.py
```

It replays steps 1 to 4 against a disposable PostgreSQL that stands in for Neon, then runs the smoke test,
a Verify mission with a signed and checked certificate, recreates the API container from nothing as a free
instance does on restart, and checks that old and new certificates are both valid. It does not reproduce
TLS, Neon, Render's proxy or sleeping instances.
