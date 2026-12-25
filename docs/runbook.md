# Runbook

One section per alert, then the operations that go with an incident. Commands start with
`python infrastructure/pilot/pilot.py`, shortened to `pilot.py`. Start with `pilot.py status`, and note the time of every
step.

## Service down

The public address does not answer. A stopped process restarts alone; the proxy holds requests for 20 seconds meanwhile.

1. `pilot.py status`, then `pilot.py compose ps` and `pilot.py compose logs --tail 100 api proxy`.
2. `pilot.py up` starts what is missing. It never deletes data.
3. If it started after an update, go back to the former files and images. Do not go back after a migration without
   restoring the backup made before it.

## Database down

The API answers 503 `database_unavailable`, and clients may retry with the same `request_id`.

1. `pilot.py compose logs --tail 100 db`. Out of space: see [Disk](#disk).
2. `pilot.py compose start db`. PostgreSQL replays its journal; what was acknowledged is kept.
3. Damaged files: [restore](#restore) a backup. Keep the volume aside, do not delete it.

## Monitoring blind

A target gives no metrics, or your alert service no longer receives `Watchdog`. The service may be fine: check it by hand
with `pilot.py status`, then `pilot.py compose restart prometheus alertmanager`.

## Certificate

It was not renewed. Private certificates renew alone every few hours: `pilot.py compose logs proxy`. Public ones need
both names to lead to this machine and ports 80 and 443 open. `pilot.py compose restart proxy` tries again.

## Server errors

More than 1 % of the answers are 5xx. `pilot.py compose logs --since 15m api`: 503 is the database, 500 is a defect. Logs
hold neither keys nor customer data. A new defect after an update: go back to the former version.

## Slow

1. Prometheus, `ais-pilot` containers: is the CPU of the API or of the database at its limit?
2. API: raise `AIS_WORKERS`, up to one per free core and 12 in all. Database: look for one organization that weighs more
   than the others, and lower its limits.
3. Memory: `docker stats`. A container over its limit is stopped and restarted.

## Abuse

Many 401 or 429. The limits are doing their work; customers are normally not affected.

1. Find the address: `pilot.py compose logs --since 10m proxy`, field `remote_ip`.
2. Cut it: remove its network from `AIS_ALLOWED_NETWORKS`, or block it in the firewall, then `pilot.py up`.
3. One key: `pilot.py admin revoke <key id>`. One account: [Lost account](#lost-account).
4. A distributed flood fills the line before it reaches this machine: only the hosting provider can stop it.

## Backup

The last backup failed or is old.

1. `pilot.py compose logs --tail 50 backup` gives the reason. A dump that could not be restored is never kept as good.
2. `pilot.py backup` tries again at once.
3. Until it works, what is written is not protected: tell the pilot organizations if it lasts.

## Disk

Under 15 % left. PostgreSQL stops when the disk is full.

1. `docker system df`, then remove unused images with `docker image prune`. Never `docker volume prune`.
2. `suite_before_…` databases left by a restore: drop those you no longer need.
3. Lower `AIS_BACKUP_KEEP_DAYS` once the backups are copied elsewhere, or enlarge the disk.

## Restore

What was written after the backup is lost. Say so before, and note the time chosen.

```sh
ls infrastructure/pilot/state/backups
python infrastructure/pilot/pilot.py backup     # keep the present state too, when it can be read
python infrastructure/pilot/pilot.py restore 20260101T000000Z --identity /media/offline/backup-identity.txt
```

The copy is checked, loaded beside the current database and counted before the swap. A bad copy or a wrong key changes
nothing. API keys revoked since the backup stay revoked, every session is closed, and the former database stays as
`suite_before_…`. Then:

- API keys created after the backup no longer exist: their owners create new ones.
- Accounts deleted, roles lowered or members removed after the backup are back: do it again.
- Usage counted after the backup is not billed.

## Lost machine

You need the project files, a backup folder and the offline key.

```sh
python infrastructure/pilot/pilot.py init
# copy the former settings to state/pilot.env, and the former backups to state/backups/
sudo chown -R 70:70 infrastructure/pilot/state/backups/*   # Linux: the account of the backup container
python infrastructure/pilot/pilot.py up
python infrastructure/pilot/pilot.py restore <latest> --identity <offline key>
python infrastructure/pilot/pilot.py import-keys <latest signing-keys file> --identity <offline key>
python infrastructure/pilot/pilot.py status
```

`init` created new passwords and a **new backup key**: move it offline, and keep the former one for the former backups.
The private TLS authority is new too: give its certificate to the clients again. If the former machine may be in other
hands, treat every secret as stolen: next section.

## Stolen secret

| What | Do | Effect |
|---|---|---|
| Customer API key | `pilot.py admin revoke <key id>` | refused at once |
| Database password | `pilot.py rotate-db [login]` | about 5 seconds of waiting |
| Certificate key | `pilot.py rotate-signing`, then `pilot.py admin signing-key revoke <kid>` | its certificates verify as revoked: tell those who hold them |
| Backup key | new `age` key pair in `secrets/backup_recipient`, `pilot.py up`, then destroy the old backups | old copies stay readable by the thief |
| Whole machine | new machine, all of the above | |

Rotating a certificate key is routine and keeps old certificates valid. Revoking is for a theft: offline verifiers learn
it only when they fetch the trust registry again.

## Lost account

`pilot.py admin reset-password <e-mail>` gives a temporary password once and closes every session. Verify the person by a
channel you already know. If the account was stolen, also look at the API keys it created.

## After the incident

Write down what was seen, when, what was done, what was lost and what would have shown it earlier. If personal data was
exposed in the European Union, the authority must usually be told within 72 hours: ask your legal adviser at once.
