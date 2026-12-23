# T63 · Local Compose validation · 2026-12-15

Codex1 ran these checks locally. Independent review is pending. This supersedes the earlier outstanding local Compose check in c1-c3-review.md.

## Reproduction

Use a local Docker engine with Compose supporting !override (tested with v5.5.1), Python 3.13, project test dependencies, the official MCP SDK and OR-Tools. Run from the repository root with the Python SDK on PYTHONPATH. The first build may download base images and locked packages.

```powershell
$env:PYTHONPATH = "sdk/python;."
python -m scripts.compose_check
```

The runner uses a unique project, synthetic credentials, PostgreSQL 17 on tmpfs, the real migration entrypoint, the topology API build and the dashboard profile. Ports are random and loopback-only. A Docker internal network prevented host port publication here, so the final run uses the Compose project bridge. No live application keys are needed. The test tears down its own stack. The dashboard build now limits inputs to the two workspace manifests, root npm files, portal config and portal source trees. Next telemetry is disabled at build and runtime.

## Observations

- All three services reported healthy. Portal root and API health responded. API and portal ran as non-root users.
- Two synthetic organizations used separate credentials per product. The official MCP client called each gateway over loopback HTTP against the containerized API. Sync created workspaces, Transfer validated manifests, Audit and Verify prepared jobs, Topology computed fixed risk and Independence analyzed evidence. Transfer export used REST to create durable records.
- All 48 initial GET checks matched expectations. For each of 12 records the owner received 200, the other organization 404, a key scoped to another product 403 and an anonymous caller 401.
- The application database role had neither superuser nor BYPASSRLS. On one connection each transaction saw only the chosen organization in resources, usage_log and sync_events. Both foreign resource inserts failed with SQLSTATE 42501. A fresh transaction without a tenant saw zero resources.
- After revoking one synthetic organization's keys and restarting the API, six reads returned 401 and the other six returned 200. PostgreSQL stayed up.
- Separate pytest run passed 24 cases in test_security, test_accounts, test_rotation, test_remote, test_oauth and test_six_profiles under tests/api. Use the isolated test database only. Ruff passed for the two changed Python files.

## Review requests

- Claude should inspect Docker build inputs, runtime privileges and startup sequencing.
- Codex2 should check the isolation matrix, transaction reuse and the independence of expected results.
- Codex3 should verify six gateway profiles and the distinction between Transfer validation and storage.

The portal check covers availability. Browser flows, database durability across a database restart, real IdP authorization and exhaustive endpoint security remain outside this run. No prior distribution was replaced.

## SHA-256 of reviewed inputs

```
8B8DCA0CC437FF5F50BDF310A69DAF45A92E8710EA97060FBF187F57E84424F4  scripts/compose_check.py
6280263922BEF1FFF98D08EC1D3F175889319E16FD30149EFB672607DB6E82DB  apps/dashboard/Dockerfile
5D5422834C5CAC5DE7DC8AA866F7CA3CD6519D00CA221B5EB0A5D9EE13EC1BAD  apps/dashboard/Dockerfile.dockerignore
32B1D2FE209D312FDBB57F8E42B4866525985127959D153945F4AA237D881A90  tests/api/test_six_profiles.py
```
