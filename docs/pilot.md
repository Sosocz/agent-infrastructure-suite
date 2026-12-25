# Private pilot

A complete installation for a few invited organizations, on one machine you control: TLS proxy, several API
processes, separate database accounts, encrypted backups that are restored to prove them, metrics and alerts.
Nothing is reachable from outside the machine until you change one setting. Incidents: [runbook](runbook.md).

## Requirements

A Linux server with Docker Engine 27 or later and Compose, 4 cores, 8 GB of memory, 40 GB of disk, Python 3.11 or
later for the operator tool (standard library only). It also runs on Docker Desktop for evaluation, with two
limits: Docker Desktop hides the clients' addresses, so limits per address count everyone together, and file
permissions on Windows do not protect the state folder.

## Install

```sh
python infrastructure/pilot/pilot.py init     # settings, passwords, backup key
python infrastructure/pilot/pilot.py up       # build, start, wait until everything answers
python infrastructure/pilot/pilot.py status   # fails until the backup key has left the machine
```

`init` writes everything under `infrastructure/pilot/state/` (or `AIS_STATE`): settings in `pilot.env`, one file per
password in `secrets/`, backups in `backups/`. The folder is private to your account and ignored by Git.

**Move `MOVE-OFFLINE-backup-identity.txt` to a password manager or an offline medium, with a second copy, and delete
it from the server.** It opens the backups. Without it no backup can be read, by anyone; if it stays on the server,
whoever takes the server takes the backups too.

## Settings

`state/pilot.env`, applied by `pilot.py up`:

| Setting | Default | Meaning |
|---|---|---|
| `AIS_PORTAL_HOST`, `AIS_API_HOST` | `pilot.localhost`, `api.pilot.localhost` | the two public names |
| `AIS_TLS` | `internal` | `internal`: a private authority created on this machine. An e-mail address: public certificates from Let's Encrypt |
| `AIS_BIND` | `127.0.0.1` | `0.0.0.0` opens the pilot to the network |
| `AIS_ALLOWED_NETWORKS` | `private_ranges` | addresses that may connect; the others are cut without an answer |
| `AIS_WORKERS` | `4` | API processes, 12 at most with the 200 connections of the database |
| `AIS_EDGE_PER_10S`, `AIS_EDGE_ANONYMOUS_PER_10S` | `600`, `100` | requests per address in 10 s, and those without credentials; the proxy reserves memory in proportion, 100 000 at most |
| `AIS_RATE_KEY_PER_SECOND`, `AIS_RATE_ORG_PER_SECOND` | `20`, `50` | per API key and per organization |
| `AIS_AUTH_PEER_PER_10S`, `AIS_AUTH_TOTAL_PER_10S` | `12`, `40` | sign-in attempts per address and in total |
| `AIS_BACKUP_EVERY_SECONDS` | `3600` | what you accept to lose |
| `AIS_BACKUP_KEEP_HOURS`, `AIS_BACKUP_KEEP_DAYS` | `48`, `30` | every backup, then one per day |

Monthly quotas per plan are in `infrastructure/pilot/plans.json`. A plan change by the operator:
`pilot.py admin set-plan <org> <plan>`.

The laboratory pages show saved results by default. To run their engines too, set `COMPOSE_PROFILES=lab` and
`AIS_LAB_URL=http://lab:8095`. The engines run in one container without secrets, reachable by the portal only.

Alerts leave through one webhook: put its address in `state/secrets/alert_webhook`, then `pilot.py up`. Until then
they are only visible on `http://127.0.0.1:9093`. Prometheus is on `http://127.0.0.1:9090`. Both listen on the machine
only: reach them through an SSH tunnel.

### Private authority

With `AIS_TLS=internal`, clients must be given the authority's public certificate:

```sh
python infrastructure/pilot/pilot.py compose exec -T proxy cat /data/caddy/pki/authorities/local/root.crt > ais-authority.crt
```

Python SDK and MCP server: `AIS_CA_FILE=/path/ais-authority.crt`. Node.js: `NODE_EXTRA_CA_CERTS`. curl: `--cacert`.
Browsers: import it for the pilot's users only. Never distribute the private key, which stays in the
`proxy-data` volume.

## Invite an organization

There is no mail provider: you deliver the codes yourself, by a channel you trust.

```sh
python infrastructure/pilot/pilot.py admin verify-email person@example.com
python infrastructure/pilot/pilot.py admin invitation-code colleague@example.com <org>   # after the owner's invitation
python infrastructure/pilot/pilot.py admin reset-password person@example.com             # check who is asking first
```

An organization that checks its own agents needs two people: AIS refuses that the account which created the agents'
keys also creates the reviewer's or the observer's.

## Accounts and secrets

| Login | Used by | Rights |
|---|---|---|
| `postgres` | the operator tool, inside the database container | administrator |
| `suite` | migrations and `pilot.py admin` | owns the tables, subject to row security |
| `ais_runtime` | API | rows of the current organization, cannot change tables or issuer keys |
| `ais_backup` | backups | reads everything, writes nothing |
| `ais_monitor` | metrics | server statistics, no customer data |

Passwords are files read by one service each, never environment variables or arguments. `pilot.py rotate-db [login]`
changes them, `pilot.py rotate-signing` changes the certificate key; certificates signed before stay valid.

## Before inviting anyone

- [ ] `pilot.py status` is entirely OK, and the backup key exists in two offline places.
- [ ] A restore was tried **with the offline copy of that key**, on another machine.
- [ ] The `state/backups` folder is copied to another place every day. A backup on the same disk does not survive it.
- [ ] A test alert reached a person, and an outside service watches the `Watchdog` alert.
- [ ] The disk is encrypted and the firewall opens only the two proxy ports.
- [ ] Names, contact, data retention and liability are agreed in writing with the pilot organizations.

## What this is not

One machine: when it stops, the service stops. No high availability, no protection against a distributed attack,
no point-in-time recovery between two backups, no independent security audit. Those need a hosting provider, an outside
supplier or an auditor.
