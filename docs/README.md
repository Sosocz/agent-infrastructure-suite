# Agent Infrastructure Suite — documentation

API and MCP infrastructure for independently checking agent work, coordinating tasks, transferring state,
measuring recorded common causes and optimizing plans. Verify, Audit, Transfer, Sync, Independence and
Topology each have dedicated product grants. The eight historical module APIs remain supported.

| Guide | What it covers |
|---|---|
| [MCP quickstart](mcp.md) | Connect an AI client; Verify a delivery with a separate checker, end to end |
| [Agent team channel](agent-team.md) | Coding agents coordinate through Agent Sync: inbox, reservations, hand-off, hooks |
| [Executor](executor.md) | Run an agent action under a Sync claim, an Autonomy permit for its exact bytes and a Docker sandbox |
| [Docker inventory](inventory.md) | Find the containers, volumes and networks that outlived their Sync lease |
| [Oracle Cloud Always Free](deploy-oracle.md) | Install all of AIS on one free Arm machine |
| [Free deployment](deploy-free.md) | Render and Neon free plans, step by step, and the local rehearsal |
| [Quickstart](quickstart.md) | From sign-up to a decided, certified mission in ten minutes (Python) |
| [Concepts](concepts.md) | Missions, items, claims vs proofs, roles, decisions |
| [Accounts, keys and billing](accounts.md) | Organizations, members, API keys, sessions, quotas, plans |
| [Products](products.md) | The eight products and what each one answers |
| [Certification](certification.md) | Exhaustive vs statistical certification (R15), signed certificates, offline verification |
| [Correctable knowledge](correctable-knowledge.md) | Conclusions that follow their sources, graded autonomy, federation, private statistics, context packing |
| [Matrix of the 22 concepts](MATRIX.md) | Maturity, limits, references and next step of each concept (French) |
| [Analysis capabilities](analysis-capabilities.md) | Independence witnesses, Topology scheduling and declared model limits |
| [Distribution](distribution.md) | Separate client and server bundles, reproducible booking recovery demo |
| [SDKs and MCP](sdks.md) | Python and TypeScript clients, MCP server for agents |
| [Private pilot](pilot.md) | One machine for a few invited organizations: TLS, backups, alerts, limits |
| [Pilote privé : résultats](PILOTE-PRIVE.md) | What was tested on the pilot, measured, and what still needs a host, a provider or an audit |
| [Runbook](runbook.md) | What to do for each alert, restore, stolen secret, lost machine |
| [Self-hosting](self-hosting.md) | Configuration, local and preproduction stacks |
| [API reference](api-reference.md) | Every route, generated from the OpenAPI description |

The machine-readable description is `schemas/openapi.json` (also served at `/openapi.json`, browsable at
`/docs` on a running API).
