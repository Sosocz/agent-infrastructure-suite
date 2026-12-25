# All of AIS on one free Oracle Cloud machine

The portal, the API, PostgreSQL, the laboratory and the Docker executor on one Arm machine of Oracle Cloud
Always Free, installed with the [private pilot](pilot.md). Oracle's limits were read on 24 and 25 December 2026 on
its [Always Free page](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm):
read them again before you rely on them.

**What was tried, and what was not.** The images build for `linux/arm64`, and the API and the portal start there
under emulation. The same stack runs on an x86 machine. **Nobody has run this guide on a real Oracle machine yet**: the
steps marked *to check* depend on Oracle's images.

## What you get for free

| | Always Free | What AIS does with it |
|---|---|---|
| Arm machine (A1) | 1 500 OCPU-hours and 9 000 GB-hours a month: 2 cores and 12 GB, all month | Measured peaks under a light load on x86: API 112 MiB, portal 78 MiB, database 64 MiB |
| Disk | 200 GB in total | 100 GB is plenty for a pilot |
| Outbound traffic | 10 TB a month | |
| PostgreSQL | No free managed service | It runs on the machine |
| Mail | Outbound port 25 is closed by default | The pilot sends no mail: you deliver the codes yourself |

The pilot asks for 4 cores and this machine has 2. It suits a few people, not a load. Three risks have no fix in AIS:

1. **No capacity.** "Out of host capacity" can appear when you create the machine. Try another availability domain, or
   later. Your home region, chosen at sign-up, cannot be changed.
2. **Reclaimed when idle.** Oracle may reclaim a machine whose processor, network and memory all stay under 20 % for
   7 days. A quiet pilot matches that description. Your protection is a copy of the backups elsewhere (step 6).
3. **One machine.** If it stops, AIS stops.

## 1. Account (only you can do this)

Create the account on `oracle.com/cloud/free`, with a home region close to your users. A real bank card is required to
check your identity. Stay on the free account: a paid one is billed beyond the limits.

## 2. Machine

In *Compute, Instances, Create instance*:

- image Canonical Ubuntu 24.04; shape Ampere `VM.Standard.A1.Flex`, 2 OCPU and 12 GB;
- a new network with a public subnet and a public IPv4 address;
- your SSH public key; a 100 GB boot volume.

In the network's default security list, add two ingress rules: source `0.0.0.0/0`, protocol TCP, destination ports `80`
and `443`. Restrict the existing rule for port 22 to your own address. Open nothing else.

## 3. Docker

Connect with `ssh ubuntu@ADDRESS`. Install Docker Engine from
[Docker's own repository for Ubuntu](https://docs.docker.com/engine/install/ubuntu/), then:

```sh
sudo usermod -aG docker ubuntu   # then log out and back in
docker version && docker compose version && python3 --version   # Docker 27 or later, Python 3.11 or later
```

*To check*: Oracle's images carry their own firewall rules, SSH only. Docker adds its rules for the ports it publishes,
which normally suffices for 80 and 443. If the site does not answer although it does on the machine itself
(`curl -k --resolve ais.example.org:443:127.0.0.1 https://ais.example.org/login`), look at `sudo iptables -L FORWARD -n --line-numbers`. Do not use UFW on these images, and do not remove the
rules for `169.254.0.2` and `169.254.2.0/24`: Oracle warns that the machine may no longer start.

## 4. AIS

```sh
git clone https://github.com/Sosocz/agent-infrastructure-suite.git
cd agent-infrastructure-suite
python3 infrastructure/pilot/pilot.py init
```

Point two DNS names of a domain you own at the machine's address, for example `ais.example.org` and
`api.ais.example.org`. Then edit `infrastructure/pilot/state/pilot.env`:

```sh
AIS_PORTAL_HOST=ais.example.org
AIS_API_HOST=api.ais.example.org
AIS_TLS=you@example.org
AIS_BIND=0.0.0.0
AIS_ALLOWED_NETWORKS=0.0.0.0/0 ::/0
AIS_WORKERS=2
COMPOSE_PROFILES=lab
AIS_LAB_URL=http://lab:8095
```

`AIS_TLS` is the address given to Let's Encrypt for the certificates. `AIS_ALLOWED_NETWORKS` opens the site to everyone:
to begin with, list only your own address. The last two lines start the engines of the laboratory; without them its
pages show the saved results. If a name is already in the file, change its line: do not add a second one.

```sh
python3 infrastructure/pilot/pilot.py up       # the first build takes a while on 2 cores
python3 infrastructure/pilot/pilot.py status
```

## 5. First account

Create it on the portal, then confirm it yourself, since no mail leaves:

```sh
python3 infrastructure/pilot/pilot.py admin verify-email you@example.org
```

## 6. Backups: the step not to skip

1. Copy `state/MOVE-OFFLINE-backup-identity.txt` to your own computer or password manager, check that you can read the
   copy, then delete it from the machine. Nobody can open the backups without it. `status` fails until this is done.
2. Every day, from your own computer, fetch the backups. They are encrypted:

   ```sh
   rsync -a --rsync-path="sudo rsync" ubuntu@ADDRESS:agent-infrastructure-suite/infrastructure/pilot/state/backups/ ais-backups/
   ```

3. Restore once on another machine before you trust them, with the [runbook](runbook.md#lost-machine). The copies
   belong to your account there, and the backup container must be able to read them:
   `sudo chown -R 70:70 infrastructure/pilot/state/backups/*`.

## 7. Executor

The [executor](executor.md) starts containers, so it runs on the machine itself, never in the API's container. Give it a
login of its own if several people use the machine: whoever controls Docker controls the machine. Choose images that
exist for `linux/arm64`, pinned by digest.

For stronger isolation, install [gVisor](https://gvisor.dev/docs/user_guide/install/), register `runsc` with Docker and
use `Sandbox(runtime="runsc")`. *To check*: AIS has not been run with gVisor yet.

## 8. Before you call it working

```sh
python3 scripts/test_postgres.py    # the whole test suite, in its own containers
```

The whole suite has never run on arm64. Under emulation on 23 December, the independent tests and ten API files gave 481
passed and 2 failed, both slowed down by the emulation, and both passed when run again
([details](QUALIFICATION-PRODUCTION.md)). A failure on the real machine is a defect to fix.

## Update

```sh
python3 infrastructure/pilot/pilot.py backup
git pull
python3 infrastructure/pilot/pilot.py up
python3 infrastructure/pilot/pilot.py status
```
