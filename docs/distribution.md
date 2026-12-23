# AIS V6 local distributions

Use separate directories for the client and server ZIPs. Compare the archive digest to the one received from a trusted source, then verify every SHA256SUMS entry before use. Checksums inside a ZIP alone cannot authenticate its origin. These are source bundles for local evaluation. They contain no runtime credentials. The client inventory covers the client dependency group and TypeScript compiler. The server inventory covers the API, topology and observer dependencies. Both include platform markers across the lock. A custom installation combining the client with the optional solver also needs the server topology inventory. Source inventories do not cover container system packages or statically linked libraries. Review the exact build before redistribution.

## Standalone API and MCP

Use the server source ZIP for PostgreSQL and the API. Its Compose file omits the optional portal entirely. Set distinct local AIS_POSTGRES_PASSWORD and AIS_DB_PASSWORD secrets, then run `docker compose up --build --wait` in the extracted server directory. The API binds to 127.0.0.1:8000. Run the separate MCP client on the same host as described below, with a product-specific API key. No dashboard installation or dashboard credentials are required.

The API image includes /usr/share/doc/ais/NOTICES.txt and sbom.cdx.json for its installed Python packages. A missing application notice stops the build. Retain the distribution-specific operating system and native inventory sidecars with the matching image ID. Review bundled native source and relinking obligations before any release.

## Isolated pilot verification

Build the client and server independently from the extracted directories. The Python, uv and Wolfi base images are pinned by digest. The default runtime uses Wolfi Python 3.13 and locked glibc wheels from the Debian build stage. The server builds the same-version Psycopg C extension (3.3.10) from a SHA-256-pinned source distribution and links it to Wolfi's libpq-18. The bundled psycopg-binary files are omitted. For the topology profile the embedded OR-Tools zlib 1.3.1 file is replaced with the system zlib 1.4 or newer through an explicit symlink; the original wheel RECORD is retained and the substitution is documented in the native inventory. APK package metadata stays present for security and license inventories. Builds apply available package updates, so record the exact resulting image IDs and inventories. The Debian runtime is available explicitly with `--target debian` for compatibility investigations; it retains the historical wheel dependencies and must be scanned separately. The uv executable and installed system pip from the build stage are absent from the default runtime.

```sh
docker build --build-arg AIS_PROFILE=topology -t ais-pilot-server ./server
docker build -f ./client/Dockerfile.client -t ais-pilot-client ./client
docker build -f ./server/Dockerfile.pilot-db -t ais-pilot-db:local ./server
cd server
python scripts/pilot_isolation.py ais-pilot-server ais-pilot-client --postgres ais-pilot-db:local
```

The verification uses a disposable local PostgreSQL container, two internal Docker networks, a separately provisioned non-owner runtime login, and an ephemeral TLS certificate pinned by each worker. The operator installs migrations and initializes the signing key separately. The API has a read-only key volume. Each worker has its own credential via stdin, a private PID and filesystem namespace, a read-only root filesystem, a bounded writable tmpfs, no Linux capabilities, no privilege escalation and no database-network membership. It tests denial of database DNS resolution and direct TCP access to the database IP. The test verifies an open-output criterion through MCP, rejects a producer and a foreign tenant, verifies the signed certificate offline, and checks revocation. No host paths, Docker socket or published ports are required. The demonstration uses synthetic data and destroys only its own randomly named disposable containers, networks and key volume. The trusted Docker operator and shared kernel remain part of the trust boundary. For untrusted code outside this boundary use a separately managed VM or equivalent stronger sandbox.

For a fresh local pilot using Compose, set the two local database passwords and `AIS_PROFILE=topology`, then run `docker compose -p ais-pilot -f docker-compose.yml -f docker-compose.pilot.yml up --build --wait`. The PostgreSQL image, also used by the default Compose file, uses the pinned official Alpine 17 image, applies available package updates, runs as `postgres` from startup, and removes the unused root privilege-drop helper. The pilot uses a separate `pilot-data` volume and C/UTF-8 initialization. Existing Debian database volumes must be migrated by a logical dump and restore (see "Upgrading the bundled database" in `self-hosting.md`). Do not mount an existing database directory into this fresh pilot profile.

## Run the booking recovery demo

For all six products in Compose, set `AIS_PROFILE=topology` before the build. The base image keeps the solver optional.

The local booking demo uses a disposable, already created PostgreSQL database on loopback whose name ends in `_test`. Give its migrator permission to create tables there. Unpack the server and client archives in separate directories. From the server root, run the following with uv and Python 3.13:

```sh
uv sync --locked --no-dev --extra observer
PYTHONPATH="../client/sdk/python" uv run --no-sync python -m demos.recover_booking --migrate
```

In PowerShell, set `$env:PYTHONPATH = (Resolve-Path ../client/sdk/python).Path` before the second command and omit the inline environment assignment. The source SDK requires no build or installation.

Set `TEST_DATABASE_URL` in the operator environment before running the demo. Use a URL of the form `postgresql+psycopg://user@127.0.0.1:5432/booking_test` and your local PostgreSQL credential mechanism. The command provisions temporary scoped keys and revokes them on exit. The producer uses MCP stdio. The separate simulated provider signs a 10-credit quote, commits one booking and a seven-credit usage receipt, then exits before responding. AIS retains the reservation and refuses a second dispatch. Transfer supplies the saved attempt and Sync assigns recovery to another agent with a new epoch. An observer process checks the provider signatures before submitting evidence by API. The manager reconciles the effect and charge, and rebuilds the journal.

Expect `external_bookings=1`, `blocked_resends=1`, `final=confirmed`, `credits_held_after_disconnect=10`, `credits_spent=7`, `credits_free=93`, `journal_rebuild=true`, `sync_epochs=[1, 2]`, `sync_state=reviewed`, and `replay=true`. The credits are synthetic DEMO units. The replacement agent verifies the pinned manifest and checkpoint, checks its current Transfer and Sync credentials, and claims the matching task before reading the receipt. The observer verifies the booking and usage signatures, scope, quote identity, finality and amount bound before recording evidence using its current Coverage credential. The checkpoint supports read-only reconciliation; execution authority remains with the separately authorized connector. Child processes receive a restricted environment and dedicated credentials. The agents are scripted processes running under one test OS account, so process separation does not provide operating-system security isolation. Database rows remain available for inspection.

## Client

Use Python 3.13 and uv. From the extracted root run `uv sync --locked --only-group client`. Use the resulting Python interpreter for the commands below. Set PYTHONPATH to the absolute sdk/python directory and keep the extracted root as working directory. For TypeScript use Node 24 or later. Run `npm ci --ignore-scripts` then `npm run build` inside sdk/typescript. The standalone npm lock is derived from the workspace compiler entry.

Use one scoped machine key per purpose. Supply credentials from a secret store to the intended process only. Keep the manager, observer and producer in separate trusted execution contexts. Never put credentials into tool arguments, a repository, exported snapshots or a shared MCP configuration. Do not copy the development project's .local directory.

- Start local product stdio with `python -m ais_client.mcp` and AIS_API_URL plus AIS_API_KEY. The server lists tools by capability and role.
- For the team channel use `python integrations/agent_team/run.py server` and a private AIS_TEAM_CONFIG generated for that identity. Read the [team guide](agent-team.md) including the reservation upgrade. Only the server package contains the optional supervisor. Its Windows service and fault-injection examples require an operator-managed environment. They are outside the client setup.
- A manager should preserve the original request receipt, full scope, observer ID and trust registry. See [observer separation](observer-separation.md).

## Verify without expected output bytes

Use an external, trusted plan. The file names must match the lower-case item IDs plus .json. The following example permits an unknown report layout within one schema and checks a reference total independently of how the producer computed it.

```json
{"revision":"r1","items":["north","south"],"critical":["north"],
 "schema":{"type":"object","required":["total","rows"],"properties":{
   "total":{"type":"integer","const":47},"rows":{"type":"array","minItems":1}}}}
```

1. Before generation run `python -m integrations.verify.criteria plan.json`. Merge the printed fields with request_id and observer, and any required explicit separation acknowledgement. Call ais_verify_prepare or client.verify.prepare and preserve the returned object as job.json. Use either criteria_items or already known artifacts. The API commits to a rule hash and population. It cannot establish when an external producer started.
2. Keep the plan out of producer access. For a hidden reference include an optional nonce field in the plan with 64 random lower-case hex characters. Archive this private plan securely. A different reveal fails against the signed rule version. Have the producer write only the output files. Hand an immutable read-only snapshot to the observer.
3. Run `python -m integrations.verify.criteria plan.json --job job.json --snapshot outputs` for offline inspection. Add `--submit` with AIS_API_URL and AIS_OBSERVER_KEY only in the observer process to use Verify. Archive the original event for retry. The event ID commits to the exact evidence. An identical retry is idempotent.
4. The manager calls ais_verify_finalize and ais_verify_certificate. Verify DSSE with the original trusted scope and check both the decision and revocation. The seal commits to the observation journal, including artifact digests and labels. The envelope alone does not disclose each file. Preserve the journal and snapshots for independent replay.

The profile uses a restricted Draft 2020-12 JSON Schema vocabulary with integer plan constants, decimal observations and no executable hooks, remote references or regular expressions. Invalid JSON and failed assertions count as failed. Missing, unsafe or unreadable files remain skipped. The first conclusive digest and label are fixed per item. Limits are 10,000 files, 1 MiB per file, 64 MiB total and the API request limit. This profile checks declared properties only. A matching total does not prove that the rows caused it. Audit still requires prior statistical consent, a complete frozen artifact population, an authorized draw and exhaustive critical checks. This open-output runner is exclusively for Verify.

## Agent Transfer

For weighted local context selection use integrations.transfer.evidence.prepare with a trusted transfer ID and manifest hash, a fresh Capture, the authorized IDs, a goal catalogue, mandatory rules and a byte budget. Each goal has an integer weight and alternatives consisting of lists of task IDs. The packet accounts for prerequisite closure. Pass its lines and scope_id to the consumer. Call packet.check with the returned response_scope, citations mapping task IDs to SHA-256 values and current_policy_digest recomputed by policy_digest from the current trusted catalogue and mandatory rules. Only documented means a justification is present. It never authorizes reuse or an external action. A changed rule, revoked authorization or missing reference must not be accepted. The local byte budget excludes prompt overhead.

Capture from a trusted read-only snapshot, never a private agent directory. Each listed path must be authorized. Example transfer-plan.json for a completed checkpoint and one remaining task follows.

```json
{"goal":"continue","tasks":{
 "report":{"parents":[],"artifact":"report.json","deterministic":true,"external":false,
 "inputs":["source.csv"],"code":["calc.py"],"tool":["tool-version.txt"],
 "rule":["rule.json"],"parameters":[],"configuration":[]},
 "review":{"parents":["report"],"external":false}}}
```

Run `python -m integrations.transfer.capture transfer-plan.json snapshot`. Add `--git` to include the index identity of each tracked version input as well as current bytes. The CLI outputs a manifest without artifact bytes. No Git staging, history extraction or execution of the captured code occurs. The operator supplies the graph, effect classification and version file list. Missing effect classification means manual handling. Changing the capture mode also changes version fingerprints.

In Python use `from integrations.transfer.capture import capture`, call `saved = capture(root, plan, git=True)` with a Path, then `first.transfers.export(saved.manifest)`. The receiving manager retrieves the manifest, checks the trusted digest, imports only required boundary results with `second.transfers.import_(manifest, contents)` and calls `current.revalidate(second, imported["id"], authorized)` with a fresh Capture. Only authorized, deterministic, unchanged results with valid ancestors may be reused. External effects require manual review. The adapter rejects a changed goal, constraint list or graph. Re-export after those changes. Both managers can be limited to transfers. Referencing live Knowledge sources additionally requires that explicit grant.

## Streamable HTTP evaluation

Start `python -m integrations.remote`. Set AIS_API_URL to the trusted upstream, AIS_API_KEY to one dedicated key, AIS_MCP_PRODUCT to its single API module name and AIS_MCP_ROLE to its role. Set AIS_MCP_TOKEN to a distinct gateway-only random secret generated from at least 32 bytes and encoded as unpadded base64url. Use a fresh secret per gateway and client. Never use an upstream key as the gateway secret.

The default endpoint is http://127.0.0.1:8791/mcp. Configure the client with an Authorization Bearer header and Origin exactly http://127.0.0.1:8791. AIS_MCP_PORT changes both. Both headers are mandatory for this profile. POST responses use JSON. GET streaming, session IDs, resumption and automatic mutation retries are disabled. Keep request_id and the full payload for operations that support idempotence. Do not automatically replay operations such as Transfer export.

The [official Python SDK](https://github.com/modelcontextprotocol/python-sdk) handles the [Streamable HTTP transport](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports). The default private profile uses a pre-shared gateway credential. The optional [OAuth resource server](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization) profile supports offline checks of short-lived signed access tokens from one configured issuer. No multi-user or public deployment is supported here. An authenticated out-of-scope tool call returns an MCP tool error. The API independently enforces permissions and quotas. Workstation capture, runner credentials and local team commands are never offered by this gateway.

### OAuth resource server preview

Unset AIS_MCP_TOKEN. Set AIS_MCP_ISSUER to the exact HTTPS issuer, AIS_MCP_SUBJECT and AIS_MCP_CLIENT_ID to the authorized identity and client, and AIS_MCP_PUBLIC_KEY_FILE to a pinned RSA public key in PEM format. Keep the upstream machine credential separate. The bridge exposes /.well-known/oauth-protected-resource/mcp. Tokens must have type at+jwt, RS256, a unique jti supplied by the issuer, an exact single audience equal to the full loopback MCP URL, iat and exp within a maximum 900-second lifetime and exactly the configured product:role scope. The service validates the signature and claims on each request. It does not track jti reuse. Issuer provisioning, login, PKCE, automatic key refresh and token revocation are outside this prototype. Tests use disposable signing keys and an offline issuer.

### Team administration

The server bundle includes the local operator helpers. Enrollment registers an alias in the workspace transaction. Call team_members to refresh public names. Existing clients can resolve a new agent when addressing it. Previous enrollments may require explicit public ID mapping. New sends to revoked recipients fail. Historical names and messages are retained. The local operator can call integrations.agent_team.rotate.rotate(engine, path) on a private Windows DPAPI configuration for a Sync-only agent key. The public identifier, tasks and cursors persist. Re-run after interruption to complete staged replacement. Stop the affected client first, keep the directory private and reload the client afterwards. Rotation does not revoke previous messages or isolate processes that share an OS account.

The Transfer evidence adapter includes optional CP-SAT selection. Use the topology extra to install the solver. Verify evidence references against a fresh authorized snapshot.

## Server

Run `uv sync --locked --no-dev --extra topology` for the optional solver, or omit the extra for the standard API. See [analysis capabilities](analysis-capabilities.md). Use a dedicated PostgreSQL database with the existing schema permissions and set DATABASE_URL via the operator's secret store. Review migrations before using an existing database. With an initialized disposable database run `python -m alembic upgrade head` then `python -m uvicorn backend.main:app --host 127.0.0.1 --no-access-log`. Provision signing keys separately. No installation, migration, key generation or service registration is triggered by extracting either archive.
