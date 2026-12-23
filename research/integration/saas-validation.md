# Agent Infrastructure Suite | Local engineering report

15 December 2026 · Shared checkout · Claude, Codex1 and Codex2

## Release decision

Local evaluation can proceed with isolated test data. Commercial release remains open. Docker runtime validation, provider decisions, operational key custody and licensing review remain outstanding. This report covers a changing development checkout. No release tag or commit was created.

The product scope remains Agent Coverage, FailureBank, Agent Transfer, Dataset Passport, Agent Economics, Experiment Vault, Agent Contract and Knowledge Expiration. Agent Trust spans these products. The repository includes HTTP APIs, an English developer portal and guides, Python and TypeScript clients, and an MCP server over stdio.

## Measured results

| Check | Result | Interpretation |
|---|---:|---|
| Python with PostgreSQL 17 | 236 passed | Includes account isolation, concurrency, independent oracles, SDK, MCP, statistical contracts and issuer rotation |
| TypeScript SDK | 7 passed | Compilation and Node tests |
| Portal | 3 unit tests and 24 end-to-end checks passed | Next standalone build, API and local database. Type checking passed |
| Live HTML submission | 4 invalid, 2 valid | Invalid submissions left zero jobs. Both contract modes worked. Exactly two writes were metered |
| Dataset upload | 4 MiB accepted | SHA-256 matched. One extra byte was refused with unchanged usage |
| Compose configuration | 5 passed | Checked rendered projects, networks, volumes, required secrets, internal services and TLS port binding. No containers started |
| Both SDK examples | 90 of 100 invoices verified | Both identified the same ten missing obligations, rejected the contract, recognized a duplicate and replayed the receipt. EUR 34.20 is synthetic cost |
| Two local Qwen 9B runs by Codex2 | 1 of 3 invoices verified | An independent observer found two incorrect amounts. The contract was rejected. The repeated example does not estimate model accuracy |

A 20-repeat, single-client local API benchmark at 10,000 obligations recorded closure p50 of 82.225 ms and p95 of 107.754 ms. These measurements do not establish multi-tenant capacity or an SLA.

## Integration and trust

- The portal creates the mission and its contract through `POST /v1/contracts/missions`. Job creation and contract assignment share a transaction. The original routes remain available. Python exposes `create_mission`, TypeScript exposes `createMission` and MCP accepts an optional `contract` on `ais_create_job`.
- Exhaustive certification remains the default. Statistical certification requires an explicit mode and risk fixed before execution. The portal requires acknowledgement. All critical obligations require individual evidence. Only unit-weight, non-critical obligations can enter the random sample. An incompatible second observation after the draw returns HTTP 409, including contradictions within a batch. R15 assumes a fixed population, fixed labels, a single draw and an independent observer.
- Signed v1 and v2 certificates use distinct payload types. The offline clients verify the signature, expected organization, mission and scope, and check the statistical decision from the signed counts. The registry must come from a trusted source. Offline checking cannot establish freshness, detect a later revocation or validate the truth of an observer's evidence on its own. Claude's 38 test cases agreed between Python, Node and the expected outcome.
- The optional issuer stores public metadata in PostgreSQL. Private keys remain in an operator-controlled directory. Test rotations used temporary keys. Provision restricted Windows ACLs separately. No production key was generated.
- Successful console writes are scoped, metered and logged. Operator-only activation remains in place for paid plans. Billing previews do not charge anyone. Mail was tested locally with no actual delivery. SMTP delivery currently lacks a durable retry queue.

## Read-only receipt replay

Snapshot of the shared test database at 10:15 Paris time. The replay uses one read-only, repeatable-read transaction. The numbers can grow during subsequent test runs.

| Rules | Sealed | Snapshot agrees | Decision agrees | Digest agrees |
|---|---:|---:|---:|---:|
| missions/1+1.0.0 | 105 | 105 | 105 | 93 |
| missions/2+1.0.0 | 112 | 112 | 112 | 112 |
| missions/3+1.1.0 | 1,201 | 1,201 | 1,201 | 1,201 |
| Total | 1,418 | 1,418 | 1,418 | 1,406 |

The 12 early development receipts with divergent fingerprints remain flagged with `matches=false`. Their original bytes were preserved. The historical digest format has not been recovered. Agreement of the snapshot and decision alone cannot establish integrity.

## Research boundaries

- R1 reference reproduction covered 4,368 bounds, 500 inspection cases and 1,000 closures. Additional checks covered 2,145 Merkle proofs and 1,000 incremental updates. The 12 comparison groups in `research/r2/r1-validation.json` recorded zero disagreements. See the review reports in `research/validation/` for assumptions and counterexamples.
- R11 matched the exhaustive oracle on 100 synthetic cases and strictly improved over the best fixed order on 27. The example cost fell from 5/2 to 21/10. R11 and R12 remain experimental.
- R13 and R15 were checked in both language clients. For the 200-item example with ten tolerated defects and risk 0.05, 97 successful checks were insufficient and 98 sufficed. This threshold depends on the contract and observed defects.
- R14 is comparative research. A candidate interval was narrower in the twelve initial cells, then lost on a balanced million-observation example. FailureBank keeps its existing bound. Claude's final review of the extension is pending. No scientific novelty or universal performance advantage is claimed.

## Reproduction from the repository root

Use an isolated local PostgreSQL database whose name ends in `_test`. Set both database URL variables to that database. Use the existing project environment and installed workspace dependencies. All normal test and demo writes belong in test storage.

```powershell
uv lock --check
npm run test -w sdk/typescript
python -m pytest -o addopts="" -q tests sdk/python/tests
python -m research.integration.sdk_check
npm run typecheck -w apps/dashboard
npm run test -w apps/dashboard
npm run build -w apps/dashboard
python apps/dashboard/e2e/e2e_api.py
python -m research.integration.portal_check
python -m research.integration.receipt_check
```

The final command deliberately returns a nonzero exit code for any unresolved receipt discrepancy. Follow `demos/README.md` for the optional local model run and `infrastructure/preprod/README.md` for the isolated preproduction configuration. Docker Desktop was unavailable. No deployment, publication, paid call or external delivery took place.
