# Docker inventory: what outlived its lease

`integrations/inventory` compares the Docker resources that really exist on a machine with the live leases of a
Sync workspace. It answers one question: which containers, volumes and networks are still there although nobody
holds them any more?

## How a resource takes part

1. Before creating the resource, the agent reserves its name in Sync, under the prefix `docker/`.
2. It creates the resource with four labels taken from the reservation receipt:

```sh
docker volume create --label ais.workspace=<id> --label ais.resource=docker/build-7 \
  --label ais.owner=<key id> --label ais.epoch=1 build-7
```

Renewing the reservation raises its epoch and the labels stay valid: they name the whole uninterrupted hold.
Resources without `ais.resource`, or of another workspace, are ignored.

## Run it

With a manager key of the workspace, on the machine to observe:

```powershell
$env:AIS_URL="https://api.example"; $env:AIS_MANAGER_KEY="ais_…"; python -m integrations.inventory <workspace>
```

| Answer | Meaning |
|---|---|
| `retained` | the lease that the labels name is live |
| `orphan_candidate` | the resource exists and that lease has ended |
| `absent` | a live lease names it and Docker does not have it |
| `unknown` | AIS cannot tell: the name was reserved again since, or by another key, or the observation is too old |

Exit code 0: nothing left behind. 1: at least one `orphan_candidate` or `unknown`. 2: no complete inventory, for
example because Docker or AIS does not answer or a label is malformed. A partial inventory is never submitted.

## Limits

- It never stops, removes or releases anything. The operator decides, after looking at the resource.
- A label is written by whoever created the resource. The connector proves that the resource exists on this Docker
  at this moment, not that its label is honest.
- One Docker, 512 resources per inventory. Other hosts and cloud providers need their own connector on the same
  API ([Sync resource inventories](sdks.md#sync-resource-inventories)).
- The clock of the machine must be right: AIS refuses observations dated in the future.

Tests: `tests/api/test_inventory.py` (API and PostgreSQL, stand-in for Docker) and `tests/test_inventory_docker.py`
(real containers and volumes).
