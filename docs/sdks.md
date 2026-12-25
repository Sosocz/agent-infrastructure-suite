# SDKs and MCP

## Python (`ais_client`, Python 3.12+)

```powershell
pip install ./sdk/python
```

- `AccountClient(url)` — sign-up, login, organizations, members, invitations, API keys, usage, invoice
  preview (session-based).
- `Client(url, api_key)` — one role per instance. Mission products are methods (`create_job`, `record`,
  `close_job`, `coverage`, `missing`, `discrepancies`, `create_contract`, `report`, `violations`, `budget`,
  `costs`, `start_audit`, `audit`, `certificate`, `export_certificate`, `verify_certificate`…). The five other
  products are namespaces: `failures`, `datasets`, `transfers`, `experiments`, `knowledge`.
- Errors raise `APIError(status, code)` with a stable machine code (`quota_exceeded`, `audit_started`…).
- Plain HTTP is refused except on loopback addresses.

See [Quickstart](quickstart.md) for an end-to-end example (executed by the test suite).

## TypeScript (`@ais/sdk`, Node 24+, server-side only)

```ts
import { AccountClient, Client, verifyCertificateOffline } from "@ais/sdk";

const ais = new Client(process.env.AIS_API_URL!, process.env.AIS_MANAGER_KEY!);
const job = await ais.createJob({ "ticket-1": 1, "ticket-2": 1 }, "Support backlog");
const report = await ais.report(job.id);
```

Same surface as the Python client (camelCase), plus `verifyCertificateOffline` for signed certificates. Never
ship an API key to a browser: the portal itself keeps keys and sessions server-side.

## MCP server for agents

The Python SDK includes a Model Context Protocol server over stdio (JSON-RPC 2.0, protocol versions
2025-11-25, 2025-06-18, 2025-03-26, 2024-11-05). It exposes 25 tools (`ais_create_job`, `ais_record_event`,
`ais_missing_items`, `ais_contract_report`, `ais_start_audit`, `ais_audit_status`, `ais_job_costs`,
`ais_export_certificate`, `ais_record_failure`, `ais_search_failures`, `ais_verify_dataset`,
`ais_knowledge_status`, …). Read-only tools are annotated as such.

```json
{
  "mcpServers": {
    "ais": {
      "command": "python",
      "args": ["-m", "ais_client.mcp"],
      "env": { "AIS_API_URL": "https://api.example.com", "AIS_API_KEY": "<agent key>" }
    }
  }
}
```

Give the agent an **`agent`** key: it can then report its work and read what is missing, but it can never
record proofs, change the contract or close the mission. The server exits with code 2 if the variables are
missing.

## Sync resource inventories

A workspace manager with a Sync key can submit up to 512 distinct resource observations to
`POST /v1/sync/lifecycle/inventories`. Each observation supplies the resource label, lease
owner ID and epoch, an observation timestamp with timezone, and the boolean `exists`.
AIS records the publisher from the authenticated key and timestamps receipt.

```python
snapshot = manager.submit_resource_inventory({"workspace": workspace, "observations": observations})
report = member.inspect_resource_inventory({
    "workspace": workspace, "inventory": snapshot["id"], "max_age_seconds": 60,
})
```

Inspection calls `POST /v1/sync/lifecycle/inspect-inventory` and compares the stored observations
with current leases in the same workspace. Stale observations return `unknown`.
An `orphan_candidate` is advisory. AIS leaves the resource and its lease intact.
TypeScript exposes `submitResourceInventory` and `inspectResourceInventory`.
MCP exposes `ais_sync_submit_resource_inventory` and `ais_sync_inspect_resource_inventory`.
For Docker, [`integrations/inventory`](inventory.md) builds the observations from what really exists on the machine.
