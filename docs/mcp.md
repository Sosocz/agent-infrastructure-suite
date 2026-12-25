# MCP quickstart

AIS is used from an AI client through its MCP server: each API key sees only the tools of its role and
products. The walk-through below is executed as a test (`tests/api/test_docs.py`): the Python blocks call
the same tool dispatcher as the stdio server, with the same arguments a client would send.

## 1. Run the server in your client

The server speaks MCP over stdio. It needs the API address and **one key per process**:

```json
{
  "mcpServers": {
    "ais-checker": {
      "command": "python",
      "args": ["-m", "ais_client.mcp"],
      "env": {"AIS_API_URL": "https://api.example.com", "AIS_API_KEY": "<observer key>"}
    }
  }
}
```

The exact file depends on the client (Claude Code, Codex, an IDE); the command and the two variables do not.
An installed Python SDK also exposes the `ais-mcp` command with the same environment variables.
Install the SDK first (`pip install ./sdk/python` from this repository). `tools/list` returns only what the
key may call: an observer key for Verify sees one tool, `ais_verify_observe`. The API checks every call
again, so a hidden tool name called anyway is refused.

For the extracted client bundle, the locked environment can also run the source SDK directly:

```powershell
uv sync --locked --only-group client
$env:PYTHONPATH = (Resolve-Path sdk/python).Path
$env:AIS_API_URL = "http://127.0.0.1:8000"
$env:AIS_API_KEY = Read-Host "Scoped API key" -MaskInput
uv run --no-sync python -m ais_client.mcp
```

In an MCP client configuration, use the absolute path to the Python interpreter in that environment and
provide these variables through the client's secret configuration. The same command works for every product.
Change the product grant on the key to change the available tools.
The server has 176 tools in total. `tests/api/test_mcp_every_tool.py` and the product tests run each of
them against the real API.

To let agents find each other by name, pass `agent_names` (name to member key ID) to
`ais_sync_create_workspace`, then call `ais_sync_resolve_agent`. A manager changes the names later with
`ais_sync_set_agent_names`, giving the `directory_revision` returned by `ais_sync_members`: a change made meanwhile
answers `stale_version`. `ais_sync_find_agent` and `ais_sync_find_capability` search every workspace the caller
belongs to, and no other.

## 2. Keys: the checker is someone else

Verify and Audit refuse an observer key created by the same member as the manager key
(`invalid_or_shared_observer`): the person who prepares the check does not also produce the evidence.
In this example, Ada owns the organization and Bob, invited as a member, creates the observer key for the
checking process. Keys are shown once; keep them in a secret manager.

```python
from hashlib import sha256

from ais_client import AccountClient, Client
from ais_client.mcp import call_tool


def tool(client, name, arguments):
    """What an MCP client gets back from tools/call."""
    out = call_tool(client, name, arguments)
    assert not out["isError"], out["content"][0]["text"]
    return out["structuredContent"]


ada = AccountClient(API_URL)
signup = ada.signup("ada@example.com", "a long passphrase", "Acme")
# A development server (AIS_DEV_MODE=1) returns verification codes; otherwise they arrive by email.
ada.verify_email(signup["email_verification"]["token"])
org = signup["organization"]["id"]
manager_key = ada.create_api_key(org, name="release-manager", role="manager", modules=["verify"])[
    "key"
]
sent = ada.invite(org, "bob@example.com")

bob = AccountClient(API_URL)
bob.verify_email(
    bob.signup("bob@example.com", "another long passphrase", "Bob")["email_verification"]["token"]
)
bob.accept_invitation(sent["invitation"]["token"])
observer = bob.create_api_key(org, name="checker", role="observer", modules=["verify"])
```

## 3. Prepare: fix the deliverables before the agent reports

The manager binds the revision, the acceptance criterion and the SHA-256 of every expected file to the
named observer. Nothing in this mission can change afterwards; retrying with the same `request_id` returns
the same mission.

```python
files = {
    "report.pdf": b"%PDF-1.7 quarterly report",
    "data.csv": b"id,amount\n1,10\n2,20\n",
    "summary.md": b"# Summary\n",
}
manager = Client(API_URL, manager_key)
mission = tool(
    manager,
    "ais_verify_prepare",
    {
        "request_id": "release-42",
        "observer": observer["id"],
        "revision": "git-3f2a9c1",
        "criterion_sha256": sha256(b"every file present and byte-identical").hexdigest(),
        "artifacts": {name: sha256(body).hexdigest() for name, body in files.items()},
        "critical": ["data.csv"],
    },
)
```

## 4. Observe: the checker reports only what it can prove

The checking process hashes what it actually finds. Here the agent claimed three files, but `summary.md`
was never written. The observer sends proofs for the two files it found, with the exact `scope` returned at
preparation and a stable `event_id`, so a retry is idempotent.

```python
found = {"report.pdf": files["report.pdf"], "data.csv": files["data.csv"]}
checker = Client(API_URL, observer["key"])
tool(
    checker,
    "ais_verify_observe",
    {
        "event": {
            "scope": mission["scope"],
            "job_id": mission["id"],
            "event_id": "check-1",
            "data": {
                "items": [
                    {"item": name, "status": "success", "sha256": sha256(body).hexdigest()}
                    for name, body in found.items()
                ]
            },
        }
    },
)
```

A proof whose digest differs from the prepared one is refused (`audit_artifact_mismatch`): a file changed
after preparation cannot be proved against the old manifest.

## 5. Status, finalize, certificate

```python
status = tool(manager, "ais_verify_status", {"job_id": mission["id"]})
assert status["unresolved"] == ["summary.md"]

decision = tool(manager, "ais_verify_finalize", {"job_id": mission["id"]})
certificate = tool(manager, "ais_verify_certificate", {"job_id": mission["id"]})
```

`finalize` is irreversible and seals the decision, here `reject`: one expected file has no proof.
The certificate is a signed DSSE envelope; it may sign a refusal. Verify it offline with the organization's
trust registry (`ais_client.verify.verify_certificate_offline`, or `verifyCertificate` in TypeScript), and
check the decision and scope as well as the signature: a valid signature proves who issued the decision,
not that the checks were right.

## Other capabilities

| Capability | Tools | What it guarantees | What it does not |
|---|---|---|---|
| Audit (statistical) | `ais_audit_prepare` (requires `consent: true` and a campaign budget), `ais_audit_start`, `ais_audit_observe`, `ais_audit_progress`, `ais_audit_finalize`, `ais_audit_certificate` | the probability of certifying a false coverage claim is at most the risk limit, for that draw; every draw spends the campaign budget | not a bound per item or per subset; a different population (one file removed) is a new campaign. See [Certification](certification.md) |
| Transfer | `ais_export_transfer`, `ais_import_transfer`, `ais_validate_transfer`, `ais_revalidate_transfer` | which recorded results are still reusable after an input, rule or source changed | no model state, no secrets, no claim that a new model call would give the same result |
| Sync | `ais_sync_create_workspace`, `ais_sync_add_task`, `ais_sync_claim_task`, `ais_sync_heartbeat`, `ais_sync_submit_result`, `ais_sync_request_review`, `ais_sync_review`, `ais_sync_release_task`, `ais_sync_send_message`, `ais_sync_read_messages`, `ais_sync_inbox`, `ais_sync_ack`, `ais_sync_presence`, `ais_sync_resolve_agent`, `ais_sync_find_agent`, `ais_sync_set_agent_names`, `ais_sync_task_status`, `ais_sync_revise_task` | one live lease per task; a late result from an expired lease is refused; retries with the same `request_id` return the first receipt | no exactly-once effect outside AIS; a claim does not authorize an external action; messages are untrusted text |

Older tool names (`ais_create_job`, `ais_record_event`, …) keep working for existing integrations.

After closing a mission, a manager can call `ais_replay_job` with its `job_id`.
The result compares the reconstructed snapshot, contract decision and journal digest
with the sealed receipt. An open mission returns `job_open`. Replay reads the
journal without sending actions to the provider.
