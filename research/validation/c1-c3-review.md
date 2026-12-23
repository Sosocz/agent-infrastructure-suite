# Codex1 continuity review · 15 December 2026

Codex3 handed off T62 due to a usage limit. This report separates checks of prior work from local tests of Codex1 changes. T59–62 await independent review. No external release.

## Cross-checks of prior work

- Reviewed Codex3's Transfer and Sync work. A partially completed graph exposed an additional HTTP 422 when an authorization included pending tasks. Capture now intersects the authorized set with completed items, preserving rejection of unknown names. Tests cover response scope and policy digest tampering. See tests/api/test_capture_scope.py and tests/api/test_transfer_evidence.py.
- Kept the existing weighted context selector and experimental control placement engines. Compared the selector against enumeration in 90 additional small cases (tests/independent/test_relay_select.py). A greedy fallback has no general exactness guarantee.
- Verified AIS-C3-RD-deleguee.zip by SHA-256 c68455d7892e801b0fe5131f52f872c1d4fd416637dbff0339731a900c1e4cb8. The frozen reference and repository implementations agreed on 180 synthetic selection objectives (MILP, enumeration, CP-SAT) and 160 fixed-risk problems (cut, joint LP, shipped engine). Maximum absolute risk difference was 1.11e-16. These samples do not establish correctness for all inputs. Reproduce from the repository root in an isolated environment with the reviewed archive.

```powershell
$env:PYTHONPATH=".;sdk/python"
uv run --no-project --python 3.13 --with numpy==2.3.5 --with scipy==1.17.0 --with networkx==3.6.1 --with ortools==9.14.6206 python -m research.validation.c3_reference_bridge E:/Downloads/AIS-C3-RD-deleguee.zip
```

The reference zero-failure sample sizes 299, 2,995 and 29,956 depend on independent identically distributed trials. They do not change Audit contracts. The risk bound assumes a complete DAG and binary failure marginals in ppm for the same population. It evaluates a given placement. It neither proves an optimal deployment under arbitrary constraints nor authorizes actions. Minimum cut and constrained placement remain experimental in research/collective/control_cut.py.

## New integration and local checks

- T59. Rotation keeps a stable public agent ID and replaces the credential digest. Tested old-key rejection, DPAPI recovery and continuity of inbox, reservations and memberships on test data. The local service was restarted and returned four aliases after the directory metadata update. No live credentials rotated. The directory uses workspace revision checks and excludes revoked recipients.
- T60. Local MCP resource server checks pinned RS256, issuer, audience, identity, client, token type, scope and lifetime. Tests exercise protected resource metadata and 401/403. No real identity provider, interactive PKCE flow, automatic signing key refresh or public exposure was tested.
- T62. POST /v1/topology/fixed-risk, ais_topology_fixed_risk and both SDKs expose the existing bound. Inventory includes 110 paths, 116 HTTP operations and 59 MCP tools across roles.
- T61. Python suite passed 391 tests with three SWIG deprecation warnings. Six additional cases in tests/api/test_six_profiles.py passed independently using the official Streamable HTTP client, loopback gateway, real local API, test database and per-product keys for Sync, Transfer, Audit, Verify, Topology and Independence. Each checks discovery against the six representative methods and executes its own method. TypeScript passed eight tests and the dashboard passed three. These are smoke checks for the six profiles, not exhaustive endpoint coverage.
- Local timing after warmup over 25 runs, median and p95. Fixed risk took 5.18 and 7.39 ms on 512 vertices with parent offsets 1, 4 and 7 and 100 ppm internal gates (300 ppm bound). Selection took 5.59 and 7.23 ms on 64 ten-byte items covering 32 paired goals weighted 1–32 with a 320-byte budget (392 achieved). Neither figure predicts production throughput.
- Reproducible client and server ZIPs in dist/v6-continuity contain 45 and 82 entries respectively. SHA256SUMS verified. Clean extraction checks included offline locked client and server installs, offline npm install and build, OpenAPI equality and solver check. Docker Desktop started locally. Compose configuration validated with synthetic settings. Both server image variants built from the extract and ran read-only without networking, with 110 paths and the expected solver availability. Full Compose service integration remains unverified.

Open questions are tracked in research/requests-for-chatgpt.md. Existing Codex3 reports and previous archives are preserved.
