# AIS · carte des capacités, lue dans le code

Écrit par `research/capability_map.py`, rien n'est saisi à la main : relancer le script après chaque changement. « Tests » : fichiers de `tests/` qui importent le module ou citent une de ses routes. Un test qui passe par le SDK ou MCP n'est pas vu : un zéro veut dire « non trouvé », pas « non testé » ; seule une mesure de couverture le dirait. « Exposé » : le module déclare des routes REST. Les briques de recherche sont hors du cœur et du pilote ; leur statut vient de leur manifeste, leurs hypothèses de `research/next/hypotheses.json`.

Cœur et intégrations : 120 modules, 214 routes REST, 106 testés. Briques de recherche : 25. Liens d'import dans le cœur : 315.

## Moteurs du cœur (`backend/engines`)

| Module | Rôle (docstring) | Lignes | Routes | Tests | Utilisé par |
|---|---|---|---|---|---|
| `adaptive` | R11 (experimental): adaptive choice of the next inspection, minimum expected cost. | 187 |  | 1 | t76_perf, bench_r11_r12 |
| `allocation` | Integer stratified observation allocation under an explicit monetary-free cost budget. | 165 |  | 1 | pulse_mission, analysis, allocation_t85_perf |
| `audit` | R15 (experimental): risk-limiting sequential audit of a finite population, exact arithmetic. | 405 |  | 4 | analysis, sampling, exact, run, operations, pilot … |
| `autonomy` | Graduated autonomy: promotion on anytime-valid evidence, demotion by an e-detector. | 233 |  | 2 | autonomy, autonomy_t93 |
| `computation` | Exact integer DAG evaluation with within-request common subexpression reuse. | 214 |  | 3 | analysis, computation_t77_perf, computation_t88_perf |
| `conclusions` | Verdicts for a web of revisable conclusions, and a full recomputation used as reference. | 237 |  | 2 | conclusion_web, conclusion_web_t92 |
| `contract` | Closed-world contract evaluation. Unknown clauses must never be silently ignored. | 51 |  | 1 | math_engine, workloads, oracles |
| `counterfactual` | Exact counterfactual evaluation in a caller-specified finite structural causal model. | 295 |  | 1 | analysis |
| `coverage` | Exact integer sufficient statistics, ratios for presentation only. | 120 |  | 2 | math_engine, missions, workloads, operations, pilot, probe … |
| `datasets` | Flat SHA-256 and ordered binary Merkle tree over fixed-sized byte chunks. | 153 |  | 3 | main, passports, workloads, oracles |
| `drift` | Exact finite replay of a fixed betting mixture for a conditional success floor. | 78 |  | 1 | analysis |
| `economics` | One effective row per charge, billed preferred to estimated. | 129 |  | 2 | math_engine, agent_economics, certification, workloads, probe, oracles |
| `exchange` | Top trading cycles for one exclusive lease per participant, in strict preference order. | 44 |  | 2 | exchange |
| `experiments` | Paired numeric comparisons. Do not execute code from a supplied manifest. | 62 |  | 6 | vault, workloads, probe, oracles |
| `failures` | Rank already tenant-filtered cases. The caller must enforce the same sampling frame. | 92 |  | 3 | failure_bank, workloads, decision, verify, oracles |
| `federation` | Verification of signed knowledge logs, and resolution of a subject among trusted issuers. | 268 |  | 2 | federation |
| `flow` | Flow Kernel: one formal core for the agentic OS, virtual environments and inter-AI continuations. | 599 |  | 4 | flow |
| `independence` | Declared provenance only. An upstream failure demands review, not an automatic verdict. | 218 |  | 4 | quorum, analysis, operations, measure, pilot, cover … |
| `keys` | Ed25519 public keys that identify someone. This file is identical in the server and the SDK. | 24 |  | 1 | federation, secure_sum, agent_economics, runtime |
| `knowledge` | Validity decisions use UTC instants. Optional decay is explanatory only. | 84 |  | 2 | recheck, expiration, workloads, oracles |
| `lifecycle` | Conservative orphan candidates from reported observations and current Sync leases. | 46 |  | 1 | lifecycle |
| `observation` | Finite joint-law value of information, using the Astra V4 Bellman recurrence. | 152 |  | 1 | analysis |
| `preview` | Preview changes to a declared dependency graph, without performing any action. | 155 |  | 2 | preview, t76_perf, t77_preview_perf |
| `privacy` | Differentially private release of integer statistics, with exact sampling. | 77 |  | 3 | privacy, privacy_t97 |
| `psychometrics` | Finite Bayesian adaptive item selection under a hard per-path budget. | 236 |  | 1 | pulse_mission, analysis, psychometrics_t87_perf |
| `pulse` | Finite cohorts. Missing outcomes can take either value, with no sampling assumption. | 236 |  | 1 | pulse_trial, pulse, pulse_trial, measure_pulse |
| `pulse_collective` | Collective Pulse: estimate each agent's reliability from agreements alone (Dawid-Skene, 1979). | 152 |  | 1 | pulse_collective, bench_collective |
| `pulse_mission` | Prospective conjunction qualification and budget-aware sequential stopping advice. | 212 |  | 1 | pulse_mission, pulse_mission_t89 |
| `pulse_prediction` | Prequential failure forecasts from a declared sequence of passive observations. | 155 |  | 1 | analysis, pulse_prediction_t86 |
| `pulse_trial` | Prospective Pulse trials: frozen protocol, exact binomial bounds, advisory selection. | 413 |  | 3 | pulse_mission, failure_bank, pulse_mission, pulse_trial, autonomy_t93, latent_hetero … |
| `quorum` | Quorum resilience under declared common-cause and individual failures. | 103 |  | 1 | analysis, independence_local_t91 |
| `recheck` | Re-evaluate declared decision rules. No observation, authorization or action here. | 182 |  | 3 | artifact_cache, conclusion_web, pulse, signal |
| `secure_sum` | Sum of integer vectors held by several parties, where the host sees only the noisy total. | 346 |  | 2 | secure_sum |
| `topology` | Bounded flexible job shop. Only declared alternatives and dependencies are modeled. | 445 |  | 7 | analysis, control_cut, experiment, operations, contention, measure … |
| `transfers` | Resume the unfinished subgraph. Tasks are opaque IDs, not instructions. | 101 |  | 6 | computation, conclusions, counterfactual, preview, recheck, trust … |
| `trust` | Federate mandatory checks without a compensating score. | 156 |  | 5 | certification, workloads, decision, verify, bench_r11_r12, oracles |

## Modules exposés (`backend/modules`)

| Module | Rôle (docstring) | Lignes | Routes | Tests | Utilisé par |
|---|---|---|---|---|---|
| `agent_contract` | — | 178 | 7 | 19 | main, assurance |
| `agent_coverage` | — | 33 | 3 | 5 | main |
| `agent_economics` | — | 621 | 4 | 10 | main, cooperative, recovery |
| `analysis` | Declared provenance and experimental scheduling with scoped, recoverable results. | 366 | 26 | 31 | main, preview, pulse_collective |
| `artifact_cache` | Tenant-local artifact bytes bound to a current publisher's Signal digest. | 192 | 3 | **0** | main |
| `assurance` | Single-capability façades using the mission engine with isolated resource kinds. | 299 | 3 | 59 | main, autonomy, pulse, pulse_trial, runtime, signal |
| `attention` | Durable attention budgets and prioritized delivery through existing Sync messages. | 315 | 4 | 2 | main, attention_t98 |
| `autonomy` | Durable autonomy ladder: permits, human approval, random audits and automatic demotion. | 394 | 8 | 3 | main |
| `certification` | Policy 3 only. Read-only planning and a versioned decision over the admitted evidence. | 372 | 5 | 31 | accounts, main, analysis, artifact_cache, assurance, attention … |
| `conclusion_web` | Durable web of revisable conclusions over Signal facts. | 893 | 9 | 2 | main |
| `discovery` | Resolve workspace identities, capabilities and lease lineage from current authority. | 204 | 4 | 28 | main |
| `exchange` | Voluntary atomic exchange of Sync leases. No file, money or external action. | 241 | 5 | 1 | main |
| `expiration` | — | 184 | 8 | 15 | main, source_catalog, transfer |
| `failure_bank` | — | 224 | 8 | 18 | main |
| `federation` | One node's verified copy of trusted knowledge logs. | 342 | 6 | **0** | main |
| `flow` | Flow Kernel on PostgreSQL: one row per flow, each operation locks only its footprint. | 504 | 3 | 4 | main, attention, preview_grants |
| `lifecycle` | Inspect reported external resources against authoritative tenant-local Sync leases. | 87 | 3 | **0** | main |
| `observation_requests` | Persist measurement requirements as existing Sync tasks, without dispatching tools. | 207 | 4 | 1 | main |
| `passports` | — | 156 | 8 | 17 | main |
| `preview` | Persisted previews of declared changes, with Audit authorization and replay. | 33 | 2 | 2 | main |
| `preview_grants` | One-time, revocable access to one Preview verdict under a live Flow capability. | 167 | 3 | 1 | main |
| `privacy` | Privacy budget of a dataset, spent by noisy releases and never refilled. | 135 | 3 | 17 | main, secure_sum |
| `pulse` | Audit extensions. Sessions hold only declared identifiers, costs and evidence hashes. | 490 | 7 | 1 | main, autonomy, conclusion_web, federation, pulse_mission, pulse_trial … |
| `pulse_collective` | Persist bounded, advisory answer aggregation in the Audit product. | 69 | 2 | 1 | main |
| `pulse_mission` | Frozen Pulse mission family and read-only adaptive qualification advice. | 115 | 2 | 1 | main |
| `pulse_trial` | Prospective Pulse trials: a protocol frozen before any cohort, then sealed Pulse sessions. | 369 | 7 | **0** | main, pulse_mission |
| `runtime` | Observed facts and internal, transactional Verify authorizations. | 356 | 2 | 7 | main, agent_economics, cooperative, recovery, recovery, measure |
| `secure_sum` | Rounds of secure aggregation: the host relays signed messages and publishes a noisy total. | 310 | 5 | 17 | main |
| `signal` | Signal: a versioned fact feed with persistent consumer cursors, evaluated by Recheck. | 324 | 7 | 2 | main, artifact_cache, conclusion_web |
| `signal_journal` | Signal persistence. The locked legacy resource remains the stable feed header. | 274 |  | 1 | artifact_cache, conclusion_web, signal |
| `source_catalog` | Organization-local source discovery over the existing Knowledge validity registry. | 103 | 2 | **0** | main |
| `sync` | Tenant-local coordination. A lease authorizes a submission, never an external effect. | 691 | 7 | 28 | main, attention, discovery, exchange, lifecycle, observation_requests … |
| `transfer` | — | 212 | 6 | 21 | main |
| `vault` | — | 138 | 6 | 10 | main |

## Autres modules du cœur et intégrations

| Module | Rôle | Lignes | Routes | Tests |
|---|---|---|---|---|
| `backend.accounts` | Self-service accounts for humans: signup, sessions, organizations, members, API keys, usage. | 965 | 27 | 14 |
| `backend.admin` | Local provisioning with database access. The API never provisions its own observers. | 195 |  | 11 |
| `backend.attestations` | AIS certificates v1/v3 (exhaustive) and v2/v4/v5 (statistical). Standalone DSSE verification, no API or | 389 |  | 7 |
| `backend.audit_family` | Optional R15 campaign accounting. Amounts are integer billionths of unit probability. | 126 |  | **0** |
| `backend.billing` | Plans, entitlements, monthly quotas and usage metering. Billing is PREPARED, not connected. | 302 |  | 10 |
| `backend.canonical` | Canonical JSON encodings behind stored digests. Bytes are part of existing receipts. | 29 |  | 1 |
| `backend.core` | Authentication, tenant-local transactions and versioned JSON documents. | 374 |  | 102 |
| `backend.credits` | Platform request credits. External-provider DEMO reservations use their separate ledger. | 211 |  | 1 |
| `backend.history` | Versioned receipt. This fingerprint compares data, it does not sign it. | 92 |  | 1 |
| `backend.issuers` | Opt-in platform issuer. Only public metadata goes into PostgreSQL. | 116 |  | 4 |
| `backend.mail` | One-time code delivery. No provider or network use by default. | 86 |  | 1 |
| `backend.main` | — | 306 |  | 48 |
| `backend.math_engine` | Stable import surface used by the mission service. | 8 |  | 2 |
| `backend.missions` | — | 407 | 5 | 38 |
| `backend.public_rate` | Bound account attempts before parsing credentials or running scrypt. | 59 |  | 1 |
| `backend.qualification` | Read-only qualification of a precommitted bounded paired experiment. | 220 |  | 3 |
| `backend.responses` | — | 131 |  | **0** |
| `backend.sampling` | R15 in the product: statistical certification of a mission, kept apart from exhaustive certification. | 151 |  | 4 |
| `backend.schemas` | — | 94 |  | 1 |
| `backend.serve` | Container startup. Migrations run first unless AIS_MIGRATE=0, for a login that cannot run them. | 43 |  | 1 |
| `integrations.agent_supervisor.__main__` | Persistent scheduler for an existing Agent Sync workspace. | 433 |  | 2 |
| `integrations.agent_supervisor.providers` | Local process adapters. Provider output is consumed as JSONL and never logged. | 196 |  | 1 |
| `integrations.agent_team.bench` | Measure the team channel with separate OS processes against a running API. | 239 |  | **0** |
| `integrations.agent_team.collab` | Measure a real team's collaboration from the server's record (not from the agents' own reports). | 97 |  | **0** |
| `integrations.agent_team.cost` | Coordination cost: what the team channel put into each agent's context. | 70 |  | 1 |
| `integrations.agent_team.enroll` | Append one machine identity to an existing local Agent Sync workspace. | 141 |  | 1 |
| `integrations.agent_team.hook` | Hook command for Claude Code and Codex: team messages and path reservations at the right steps. | 194 |  | 2 |
| `integrations.agent_team.provision` | Provision a team of coding agents on Agent Sync through the public account API. | 116 |  | 2 |
| `integrations.agent_team.rotate` | Operator-only rotation of an existing Sync agent secret without changing its public ID. | 90 |  | 2 |
| `integrations.agent_team.run` | Launcher usable from any client config: `python integrations/agent_team/run.py server|hook`. | 26 |  | **0** |
| `integrations.agent_team.secret` | Protect an agent's API keys at rest with Windows DPAPI (current user scope). | 115 |  | 1 |
| `integrations.agent_team.server` | MCP stdio server: a coding agent's view of its team on Agent Sync. | 389 |  | 1 |
| `integrations.agent_team.service.check` | Check that the supervised Agent Sync keeps the team's state across a restart and a crash. | 118 |  | **0** |
| `integrations.agent_team.service.supervisor` | Supervisor that keeps the local Agent Sync API running, independent of any AI session. | 284 |  | 1 |
| `integrations.agent_team.team` | Agent Sync as a team channel for coding agents (D-15). Shared by the MCP server and the hooks. | 425 |  | 6 |
| `integrations.mcp_v2.conformance` | Run the upstream fixture only. Never send these probes to an AIS service. | 89 |  | **0** |
| `integrations.mcp_v2.gateway` | Isolated SDK 2 adapter. Explicit local origins and single-principal credentials. | 129 |  | **0** |
| `integrations.mcp_v2.smoke` | Test process only. Synthetic credentials arrive on stdin. | 82 |  | **0** |
| `integrations.oauth` | Offline, single-principal MCP resource server profile. No authorization server. | 89 |  | 1 |
| `integrations.oauth_tenants` | Offline multi-user authorization boundary. No HTTP listener or upstream secret. | 92 |  | 2 |
| `integrations.remote` | Single-principal Streamable HTTP bridge. No local runner or workstation tools. | 262 |  | 5 |
| `integrations.transfer.capture` | Capture explicit file inputs and optional Git index identities. No model or shell history. | 186 |  | 6 |
| `integrations.transfer.evidence` | Local Transfer evidence selection. Only trusted application code owns a Packet. | 280 |  | 4 |
| `integrations.transfer.latent` | Compatibility imports for the Transfer relative-embedding adapter. | 6 |  | 1 |
| `integrations.transfer.resume` | Closed local text-index runner and Transfer consumer. | 169 |  | 2 |
| `integrations.verify.cooperative` | Operator-provisioned destinations for the existing committed Verify protocol. | 120 |  | 5 |
| `integrations.verify.criteria` | Offline JSON Schema observer. Only the observer process submits evidence. | 187 |  | 2 |
| `integrations.verify.files` | Check a trusted CSV against a read-only snapshot. Emits ais_record_event arguments. | 95 |  | 1 |
| `integrations.verify.private` | Compatibility imports for the SDK's host-authorized private observation connector. | 11 |  | 1 |
| `integrations.verify.recovery` | Operator-owned local recovery fence, kept outside the PostgreSQL restore set. | 223 |  | 5 |

## Briques de recherche (`research/next/bricks`, hors cœur)

| Brique | Titre | Version | Statut | Accès | Hypothèses | Constats (dont négatifs) | Tests | Bancs |
|---|---|---|---|---|---|---|---|---|
| `adaptive_gate` | Promotion gate for an adaptive stream of candidates | 0.3.0 | experimental | outcomes | — | 4 (2) | 2 | 3 |
| `blame` | Decisive step of a failed run, by random replays | 0.2.0 | experimental | agent | — | 2 (1) | 1 | 1 |
| `calibrate` | Certified rate from a cheap judge and few exact labels | 0.2.0 | experimental | outcomes | — | 2 (1) | 1 | 1 |
| `cascade` | Worst-case work triggered by corrections | 0.1.0 | experimental | agent | — | 2 (1) | 1 | 1 |
| `compute_controller` | When to stop asking again | 0.1.0 | experimental | text | — | 2 (1) | 1 | 1 |
| `credit` | Which memory causes success | 0.2.0 | experimental | text | supported 2 | 6 (2) | 1 | 4 |
| `effects` | Recovery strategies for one external effect | 0.2.0 | experimental | agent | — | 2 (1) | 1 | 1 |
| `epistemic_boundary` | What can be claimed with missing outcomes | 0.1.0 | experimental | outcomes | — | 2 (1) | 1 | 1 |
| `equilibrium` | Where a self-written memory ends up | 0.1.0 | experimental | text | being_tested 1, refuted 2 | 5 (3) | 1 | 2 |
| `evidence` | Evidence that travels | 0.1.0 | experimental | outcomes | — | 2 (1) | 1 | 1 |
| `forget` | What can be forgotten | 0.1.0 | experimental | text | being_tested 1 | 4 (2) | 1 | 1 |
| `frontier` | Cheapest configuration with a certified loss | 0.1.0 | experimental | outcomes | — | 2 (1) | 1 | 4 |
| `horizon` | Reliability over many repetitions from few trials | 0.1.0 | experimental | outcomes | supported 1 | 3 (1) | 2 | 2 |
| `intent_integrity` | Does the figure still answer the question | 0.1.0 | experimental | outcomes | — | 2 (1) | 1 | 2 |
| `labels` | Signed information-flow labels across agents | 0.2.0 | experimental | agent | — | 2 (1) | 1 | 1 |
| `locate` | Which memory went stale | 0.3.0 | experimental | text | being_tested 1 | 7 (4) | 1 | 1 |
| `portable` | One tool, every AI | 0.1.0 | experimental | text | being_tested 1 | 4 (3) | 1 | 1 |
| `portfolio` | Who should try next | 0.1.1 | experimental | outcomes | refuted 2 | 5 (4) | 1 | 1 |
| `preflight` | Is this experiment worth its cost | 0.1.0 | experimental | text | — | 4 (1) | 1 | 2 |
| `promises` | Read the answer | 0.2.2 | experimental | text | refuted 1 | 9 (6) | 1 | 2 |
| `referee` | One stopping rule for comparing versions of an agent | 0.1.0 | experimental | outcomes | — | 5 (3) | 1 | 2 |
| `semantic_contract` | Fewest fields that keep every decision | 0.1.0 | experimental | text | — | 2 (1) | 1 | 2 |
| `sentinel` | Alarm for a promise that no longer holds | 0.1.0 | experimental | outcomes | being_tested 1 | 6 (3) | 1 | 2 |
| `settle` | Stop when no affordable answer can change the verdict | 0.2.0 | experimental | outcomes | — | 3 (1) | 2 | 1 |
| `skill_lifecycle` | Promote and retire a lesson on evidence | 0.1.0 | experimental | text | — | 3 (2) | 1 | 1 |

## Écarts trouvés automatiquement

- Aucun test trouvé par import ni par route (à vérifier par couverture) : `backend.audit_family`, `backend.modules.artifact_cache`, `backend.modules.federation`, `backend.modules.lifecycle`, `backend.modules.pulse_trial`, `backend.modules.source_catalog`, `backend.responses`, `integrations.agent_team.bench`, `integrations.agent_team.collab`, `integrations.agent_team.run`, `integrations.agent_team.service.check`, `integrations.mcp_v2.conformance`, `integrations.mcp_v2.gateway`, `integrations.mcp_v2.smoke`.
- Moteurs que rien n'importe : aucun.
- Counterfactual : dit « absent » dans l'inventaire du 16 décembre, présent dans le code : `backend/engines/counterfactual.py`.
