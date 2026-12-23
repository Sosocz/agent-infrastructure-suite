# AIS independent quality tooling

The tools in this directory run locally against disposable infrastructure. They
are separate from the production Python and JavaScript dependency locks.
No hosted scanning account, external agent, real provider or payment service is required.

| Project | License / scope reviewed | Actual AIS use and decision |
|---|---|---|
| [Schemathesis](https://github.com/schemathesis/schemathesis/releases/tag/v4.36.3) | MIT | Added as a schema-generated API check. Found a real PostgreSQL bigint-overflow HTTP 500 in GET /v1/jobs; fixed and regression-tested. |
| [MCP Inspector](https://github.com/modelcontextprotocol/inspector/releases/tag/2.20.0) | MIT / Apache-2.0 transition; documentation CC-BY-4.0 | Added the independent CLI with locked npm dependencies. Strict discovery and a real call for each of the six scoped products. No proxy UI or persistent secret store. |
| [Trivy](https://github.com/aquasecurity/trivy) | Apache-2.0 | Candidate for actual container-image scanning when Docker is available. The project had a [documented supply-chain compromise](https://github.com/aquasecurity/trivy/security/advisories/GHSA-69fq-xp46-6x23); use a verified release and signature before execution. No new image was built or scanned in this session. |
| [Semgrep](https://github.com/semgrep/semgrep/releases/tag/v1.190.0) | LGPL-2.1-or-later engine; separate rules licensing | Evaluated standalone with our own local rules, metrics and version check disabled. Seven dynamic SQL review matches use fixed statements or safely quoted operator identifiers. Its current pinned MCP and wcmatch dependencies have known advisories, so the evaluated lock is kept as evidence and excluded from the active quality setup. |
| [OSV Scanner](https://github.com/google/osv-scanner/releases/tag/v2.8.0) | Apache-2.0 | Added a digest-pinned lockfile scanner. It detected the vulnerable Protobuf version used by OR-Tools 9.14. Upgrading OR-Tools and Protobuf cleared the reported issue. |
| [Hypothesis](https://github.com/HypothesisWorks/hypothesis/blob/master/LICENSE.txt) | MPL-2.0; file-level obligations if distributing modifications | Already a Schemathesis dependency. Added independent generated exact-arithmetic checks for Audit, with 150 CDF and 100 PPR examples against direct integer oracles. |
| [Testcontainers Python](https://github.com/testcontainers/testcontainers-python) | Apache-2.0 | Could initialize a disposable PostgreSQL container for portable testing. Existing isolated PostgreSQL and role fixtures work without Docker; the daemon was unavailable. Defer until a real container test can be validated. |
| [OpenTelemetry Python](https://github.com/open-telemetry/opentelemetry-python) | Apache-2.0 | Already installed (SDK 1.46.1), with route-only traces. Added optional standard HTTP duration histogram using the existing SDK. Tests enforce bounded dimensions and no raw identifiers. |
| [Temporal](https://github.com/temporalio/temporal) | MIT server | Durable workflows and retries are useful for an orchestration integration. AIS already commits unknown external effects and uses real PostgreSQL fencing and recovery. No new workflow service required for the present products. Temporal's workflow retry semantics cannot establish provider-side exactly-once effects. |
| [OpenMeter](https://github.com/openmeterio/openmeter) | Apache-2.0 repository | Future usage aggregation and billing integration candidate. AIS already records admitted operations and enforces transactional quotas locally; external metering must not replace that authority or the economic reservation ledger. No real billing catalogue or authorized provider integration yet. |
| [Lago](https://github.com/getlago/lago) | AGPL-3.0 repository; separately review enterprise components | Candidate external billing/invoicing service. AGPL obligations, including relevant network-use source obligations for modified covered software, require review before using code in a proprietary SaaS. No billing code imported. |
| [TLA+ / TLC](https://github.com/tlaplus/tlaplus) | MIT; review bundled artifacts before redistribution | Useful for a new multi-node coordination specification. Existing local finite-state oracles and real database concurrency tests already exercise the current protocol. No new distributed protocol introduced here. |
| [OR-Tools](https://github.com/google/or-tools/releases/tag/v9.15) | Apache-2.0 | Already used for CP-SAT, min-cut and other optimization. Upgraded 9.14.6206 to 9.15.6755 and Protobuf 6.31.1 to 6.33.6 for [CVE-2026-0994](https://github.com/advisories/GHSA-7gcm-g887-7qv7). Existing exact and feasible schedules checked; source SBOM and notices regenerated. |
| [Z3](https://github.com/Z3Prover/z3/releases/tag/z3-5.5.0) | MIT | Added as development-only SMT solver. Proved integer conservation and nonnegative balances for the settlement arithmetic under the stated preconditions. Real transaction and signature handling remain covered by PostgreSQL tests. |

These are license identifications from upstream and the installed dependency metadata.
The separate development tools are not incorporated into the packaged SaaS server or SDK.
Review the exact built image, native libraries and distribution obligations before release.

## Run locally

Requires Python 3.13, uv, the root application environment and a disposable loopback
PostgreSQL database ending in _test. Provide TEST_DATABASE_URL privately as for the
main tests. Do not point the tools at an external or production system.

~~~powershell
uv sync --locked --extra topology --extra observer --extra remote
uv sync --project quality --locked --python 3.13 --no-dev
$env:PYTHONPATH = ".;sdk/python"
uv run --no-sync python -m quality.run_schema
quality/.venv/Scripts/python -m pytest -q -p no:cacheprovider quality/test_properties.py
uv run --no-sync python -m quality.run_osv
~~~

The schema runner starts an ephemeral API and uses a disposable manager key. It
checks all 119 operations for server errors and checks the response schema on successful
responses, using a bounded number of generated examples. This is supplementary
coverage, not a substitute for the product-specific tests of roles, signatures,
transactions and statistical guarantees. Tool reports are written under
.local/quality/, where the synthetic key is revoked when the process exits.

For Inspector, use Node 24.22.1 or later on the supported 24.x line. The validation
used a portable Node 24.24.0 Windows executable extracted from the upstream zip
with SHA-256 97cde0e6f2bfc44422cdb37ea507ca06f257b8bd70852ee532d44684e46561fc.
The executable's OpenJS Foundation Authenticode signature was valid. See the
[Node release](https://github.com/nodejs/node/releases/tag/v24.24.0).
The local runner uses .local/quality/node-v24.24.0-win-x64/node.exe if present,
or the compatible Node on PATH.

~~~powershell
npm --prefix quality/inspector ci --ignore-scripts --no-audit --no-fund
uv run --no-sync python -m quality.run_inspector
~~~

Each Inspector session uses a temporary read-only config with a disposable scoped
key, memory-only secret store, local stdio transport, and strict discovery.
The runner calls one tool per product through the independently maintained client.
No web UI, OAuth flow or remote host is connected.

The OSV runner verifies SHA-256 of its official Windows release and only scans
the declared lockfiles. It fails on vulnerability findings or scanner failure.
The historical Semgrep evaluation can be reproduced from the pinned evaluation
files in quality/evidence/ after upstream dependency advisories are resolved;
the original local rules remain under quality/semgrep/rules.yml.

## Observed results

See quality/evidence/results.json for actual test and security outcomes
and raw latency samples. The solver comparison uses unchanged AIS problem instances
and the same median timing method. The OpenTelemetry comparison uses local
in-process health requests with an in-memory metric reader. External exporter
latency and actual production workloads were not measured.

## Commercial image qualification

The December 18 commercial candidate uses Wolfi Python 3.13, following an image comparison against Debian slim and Distroless Debian 13. The locked application engines are retained. The Linux server builds Psycopg C 3.3.10 from its checksum-pinned source and uses the distribution's libpq; it replaces the old bundled OR-Tools zlib with the distribution's zlib. Rebuild and scan the exact image IDs. The historical Debian target remains available for compatibility checks.

The following tools run only during qualification, and are excluded from the SDK and server images. [Syft 1.58.0](https://github.com/anchore/syft/releases/tag/v1.58.0) and [Grype 0.124.0](https://github.com/anchore/grype/releases/tag/v0.124.0) are Apache-2.0. [ScanCode Toolkit 33.0.0](https://github.com/aboutcode-org/scancode-toolkit/releases/tag/v33.0.0) is Apache-2.0, with its reference datasets under CC-BY-4.0 and separately licensed third-party components. The pinned Windows release archives were verified against the upstream release digests. [Wolfi](https://github.com/wolfi-dev/os) build recipes are Apache-2.0; installed packages have individual licenses.

Run the local image qualification from the repository root with the verified executables and four images already built locally. The output directory must be new.

```powershell
python -m quality.run_image_compliance .local/new-image-evidence topology=ais-commercial-final-topology:local base=ais-commercial-final-base:local client=ais-commercial-client:local db=ais-pilot-db:local --syft .local/commercial-gates/syft.exe --grype .local/commercial-gates/grype.exe --trivy .local/pilot-validation/trivy.exe --scancode .local/commercial-gates/scancode-env/Scripts/scancode.exe
python -m quality.wolfi_sources .local/new-image-evidence/topology.syft.json .local/new-wolfi-sources
```

The source collector authenticates the Wolfi source repository index using a release key from the pinned Wolfi image, matches each origin/version/build commit, verifies the APK v2 index control checksum and verifies the source data SHA-256. Source APKs themselves are unsigned. Missing sources are recorded explicitly. ScanCode analyses the exact deduplicated notice texts; Syft's package inventory and Grype findings remain separate from Trivy results. No vulnerability ignore flags are applied. The remaining image findings, source evidence and binary redistribution limitations are recorded in the commercial candidate validation file; neither source bundle delivery nor these scans provides a legal clearance for redistribution of every binary.

