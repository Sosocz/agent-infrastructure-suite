# Accounts, organizations, keys and billing

## Sign-up and sessions

`POST /v1/account/signup` creates a user, an organization (`org_…`) owned by that user and a session token
(`ais_sess_…`). The email must be verified (`POST /v1/account/verify-email`) before API keys can be created.
Without a mail provider, an operator verifies the address directly (`python -m backend.admin
verify-email <address>`); development servers (`AIS_DEV_MODE=1`) return the code in the response.

Sessions are sent as `Authorization: Bearer ais_sess_…` on account and organization routes. They expire after
`AIS_SESSION_TTL_HOURS` (default 168). Changing the password revokes every other session. Ten failed logins
within 15 minutes lock the address temporarily (HTTP 429). Passwords are stored with scrypt.

## Organizations and members

| Member role | Can |
|---|---|
| `viewer` | read the console (missions and products, usage) |
| `developer` | + create API keys and revoke its own keys; run manager actions from the console (create a mission and its contract, start a sample audit, close a mission, record a failure, register a dataset, track a knowledge source) |
| `admin` | + invite members, change roles, revoke any key, read the invoice preview |
| `owner` | + change the plan; an organization always keeps at least one owner |

Invitations (`POST /v1/orgs/{org}/invitations`) are valid 72 hours and can only be accepted by a verified
user with the invited address. A user can belong to several organizations; the portal has a switcher.

## API keys

`POST /v1/orgs/{org}/api-keys` with a name, a key role (`manager`, `agent`, `observer`, `reviewer`,
`reader`) and the products it may call. The secret (`ais_…`) is returned **once**; only its SHA-256 digest is
stored. A key can only use products included in the organization's plan. Revoked keys stop working
immediately. Product routes take the key in `X-API-Key`.

## Plans, quotas and invoices

`GET /v1/plans` lists the catalogue. Default plans:

| Plan | Requests / month | Over quota | Self-service |
|---|---|---|---|
| Free | 10,000 | refused with HTTP 429 `quota_exceeded` | yes |
| Team | 1,000,000 | served and counted as overage | no (HTTP 402 `payment_setup_required`) |
| Enterprise | unlimited | — | no |

Prices are not set in the default catalogue (`null`); operators can provide their own catalogue with
`AIS_PLANS_FILE`. Successful product requests are counted per product and per calendar month (UTC) inside
the request's transaction: a failed or refused request is never counted. Console reads with a session are not
counted; console manager actions are counted like API requests and logged with the member who ran them.

The console never records agent, observer or reviewer events: proofs must come from a separate process holding
its own API key, so a member cannot attest the work of an agent from the browser.

Operators can also cap requests per second per key and per organization (HTTP 429 `rate_limited`,
`Retry-After: 1`).

`GET /v1/orgs/{org}/usage` returns the month's counters; `GET /v1/orgs/{org}/billing/preview` returns the
invoice lines (subscription, requests over quota) with amounts when prices are configured. **No payment
provider is connected**: paid plans are activated by an operator (`python -m backend.admin set-plan`).
