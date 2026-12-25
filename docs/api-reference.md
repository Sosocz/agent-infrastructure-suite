# API reference

Generated from `schemas/openapi.json` by `python -m scripts.api_docs`; do not edit by hand.
Authentication: `X-API-Key` for product routes, `Authorization: Bearer <session>` for account
and organization routes. Request and response schemas: `schemas/openapi.json`.

## Accounts

| Method | Path | Summary |
|---|---|---|
| `POST` | `/v1/account/invitations/accept` | Accept Invitation |
| `POST` | `/v1/account/login` | Login |
| `POST` | `/v1/account/logout` | Logout |
| `GET` | `/v1/account/me` | Me |
| `POST` | `/v1/account/password` | Change Password |
| `POST` | `/v1/account/signup` | Signup |
| `POST` | `/v1/account/verify-email` | Verify Email |

## Organizations, keys, usage and billing

| Method | Path | Summary |
|---|---|---|
| `POST` | `/v1/orgs` | Create Org |
| `GET` | `/v1/orgs/{org}` | Get Org |
| `GET` | `/v1/orgs/{org}/api-keys` | List Keys |
| `POST` | `/v1/orgs/{org}/api-keys` | Create Key |
| `DELETE` | `/v1/orgs/{org}/api-keys/{key_id}` | Revoke Key |
| `GET` | `/v1/orgs/{org}/billing/checkouts` | List Test Checkouts |
| `POST` | `/v1/orgs/{org}/billing/checkouts` | Create Test Checkout |
| `POST` | `/v1/orgs/{org}/billing/checkouts/{checkout}/simulate` | Simulate Payment |
| `GET` | `/v1/orgs/{org}/billing/preview` | Billing Preview |
| `GET` | `/v1/orgs/{org}/billing/test-catalog` | Payment Test Catalog |
| `GET` | `/v1/orgs/{org}/credits` | Credit Balance |
| `GET` | `/v1/orgs/{org}/credits/history` | Credit History |
| `POST` | `/v1/orgs/{org}/invitations` | Invite |
| `GET` | `/v1/orgs/{org}/members` | Members |
| `DELETE` | `/v1/orgs/{org}/members/{user_id}` | Remove Member |
| `PATCH` | `/v1/orgs/{org}/members/{user_id}` | Change Role |
| `POST` | `/v1/orgs/{org}/subscription` | Change Plan |
| `GET` | `/v1/orgs/{org}/trust` | Public Keys |
| `GET` | `/v1/orgs/{org}/usage` | Org Usage |
| `GET` | `/v1/plans` | List Plans |

## Missions (shared by Coverage, Contract, Economics)

| Method | Path | Summary |
|---|---|---|
| `POST` | `/v1/events` | Record |
| `GET` | `/v1/jobs` | List Jobs |
| `POST` | `/v1/jobs` | Create Job |
| `GET` | `/v1/jobs/{id}/certificate` | Certificate |
| `POST` | `/v1/jobs/{id}/certificate/export` | Export Certificate |
| `POST` | `/v1/jobs/{id}/certificate/verify` | Verify Certificate |
| `POST` | `/v1/jobs/{id}/close` | Close Job |
| `POST` | `/v1/jobs/{id}/inspection-plan` | Plan |
| `GET` | `/v1/jobs/{id}/replay` | Replay |
| `POST` | `/v1/jobs/{id}/revoke-certificate` | Revoke |

## Agent Coverage

| Method | Path | Summary |
|---|---|---|
| `POST` | `/v1/coverage/events` | Record |
| `POST` | `/v1/coverage/jobs` | Create Job |
| `GET` | `/v1/coverage/jobs/{id}` | Coverage Report |
| `POST` | `/v1/coverage/jobs/{id}/close` | Close Job |
| `GET` | `/v1/coverage/jobs/{id}/discrepancies` | Discrepancies |
| `GET` | `/v1/coverage/jobs/{id}/missing` | Missing |

## Agent Contract

| Method | Path | Summary |
|---|---|---|
| `POST` | `/v1/contracts` | Create Contract |
| `POST` | `/v1/contracts/missions` | Create Mission |
| `GET` | `/v1/contracts/{id}/audit` | Audit Status |
| `POST` | `/v1/contracts/{id}/audit/start` | Start Audit |
| `GET` | `/v1/contracts/{id}/report` | Report |
| `POST` | `/v1/contracts/{id}/validate` | Report |
| `GET` | `/v1/contracts/{id}/violations` | Violations |

## Agent Economics

| Method | Path | Summary |
|---|---|---|
| `POST` | `/v1/economics/budgets` | Budget |
| `GET` | `/v1/economics/compare` | Compare |
| `POST` | `/v1/economics/events` | Record |
| `GET` | `/v1/economics/forecast` | Forecast |
| `GET` | `/v1/economics/jobs/{id}` | Cost Report |

## FailureBank

| Method | Path | Summary |
|---|---|---|
| `GET` | `/v1/failures` | List Failures |
| `POST` | `/v1/failures` | Add |
| `POST` | `/v1/failures/attempts` | Observe |
| `GET` | `/v1/failures/cohorts/{id}` | Cohort Report |
| `POST` | `/v1/failures/compatibility` | Set Policy |
| `POST` | `/v1/failures/search` | Search |
| `GET` | `/v1/failures/statistics` | Statistics |
| `POST` | `/v1/failures/{id}/resolution` | Resolve |

## Dataset Passport

| Method | Path | Summary |
|---|---|---|
| `GET` | `/v1/datasets` | List Datasets |
| `POST` | `/v1/datasets/fingerprint-stream` | Streamed |
| `POST` | `/v1/datasets/register` | Register |
| `GET` | `/v1/datasets/{id}/lineage` | Lineage |
| `GET` | `/v1/datasets/{id}/passport` | Passport |
| `GET` | `/v1/datasets/{id}/privacy` | Budget |
| `POST` | `/v1/datasets/{id}/privacy` | Set Budget |
| `POST` | `/v1/datasets/{id}/privacy/releases` | Release |
| `POST` | `/v1/datasets/{id}/secure-sums` | Open Round |
| `GET` | `/v1/datasets/{id}/secure-sums/{round_id}` | Read Round |
| `POST` | `/v1/datasets/{id}/secure-sums/{round_id}/close` | Close |
| `GET` | `/v1/datasets/{id}/secure-sums/{round_id}/inbox` | Inbox |
| `POST` | `/v1/datasets/{id}/secure-sums/{round_id}/messages` | Send |
| `POST` | `/v1/datasets/{id}/verify` | Verify |
| `POST` | `/v1/datasets/{id}/verify-block` | Verify Block |
| `POST` | `/v1/datasets/{id}/versions` | Append |

## Agent Transfer

| Method | Path | Summary |
|---|---|---|
| `GET` | `/v1/transfers` | List Transfers |
| `POST` | `/v1/transfers/export` | Store |
| `POST` | `/v1/transfers/import` | Restore |
| `POST` | `/v1/transfers/validate` | Validate |
| `GET` | `/v1/transfers/{id}` | Retrieve |
| `POST` | `/v1/transfers/{id}/revalidate` | Recheck |

## Experiment Vault

| Method | Path | Summary |
|---|---|---|
| `GET` | `/v1/experiments` | List Experiments |
| `POST` | `/v1/experiments` | Create |
| `POST` | `/v1/experiments/{id}/artifacts` | Artifact |
| `GET` | `/v1/experiments/{id}/compare` | Compare |
| `GET` | `/v1/experiments/{id}/manifest` | Manifest |
| `POST` | `/v1/experiments/{id}/metrics` | Metrics |

## Knowledge Expiration

| Method | Path | Summary |
|---|---|---|
| `GET` | `/v1/knowledge` | List Knowledge |
| `POST` | `/v1/knowledge` | Create |
| `GET` | `/v1/knowledge/catalog` | Discover |
| `POST` | `/v1/knowledge/catalog` | Register |
| `GET` | `/v1/knowledge/expired` | Expired |
| `GET` | `/v1/knowledge/federation/entries` | Entries |
| `POST` | `/v1/knowledge/federation/entries` | Append |
| `GET` | `/v1/knowledge/federation/heads` | Heads |
| `POST` | `/v1/knowledge/federation/issuers` | Trust |
| `POST` | `/v1/knowledge/federation/issuers/state` | Set State |
| `GET` | `/v1/knowledge/federation/resolve` | Resolve |
| `GET` | `/v1/knowledge/{id}/as-of` | Historical |
| `GET` | `/v1/knowledge/{id}/history` | History |
| `POST` | `/v1/knowledge/{id}/invalidate` | Invalidate |
| `POST` | `/v1/knowledge/{id}/refresh` | Refresh |
| `GET` | `/v1/knowledge/{id}/status` | Status |

## API key grants

| Method | Path | Summary |
|---|---|---|
| `GET` | `/v1/capabilities` | Capabilities |

## Verify

| Method | Path | Summary |
|---|---|---|
| `POST` | `/v1/verify/observe` | Observe |
| `POST` | `/v1/verify/prepare` | Verify Prepare |
| `POST` | `/v1/verify/runtime/{job}/observe` | Observe |
| `GET` | `/v1/verify/runtime/{job}/status` | Status |
| `POST` | `/v1/verify/{id}/certificate` | Export |
| `POST` | `/v1/verify/{id}/check` | Check |
| `POST` | `/v1/verify/{id}/finalize` | Finalize |
| `POST` | `/v1/verify/{id}/revoke` | Revoke |
| `GET` | `/v1/verify/{id}/status` | Status |

## Audit

| Method | Path | Summary |
|---|---|---|
| `POST` | `/v1/audit/adaptive-test` | Plan Adaptive Test |
| `GET` | `/v1/audit/adaptive-test/{id}` | Adaptive Test Result |
| `POST` | `/v1/audit/allocation` | Allocation |
| `GET` | `/v1/audit/allocation/{id}` | Allocation Result |
| `POST` | `/v1/audit/autonomy` | Create |
| `GET` | `/v1/audit/autonomy/{id}` | Status |
| `POST` | `/v1/audit/autonomy/{id}/observe` | Observe |
| `GET` | `/v1/audit/autonomy/{id}/permits` | Permits |
| `POST` | `/v1/audit/autonomy/{id}/permits` | Request Permit |
| `POST` | `/v1/audit/autonomy/{id}/permits/{permit}/approve` | Approve |
| `POST` | `/v1/audit/autonomy/{id}/permits/{permit}/redeem` | Redeem |
| `POST` | `/v1/audit/autonomy/{id}/reset` | Reset |
| `POST` | `/v1/audit/cache` | Publish |
| `POST` | `/v1/audit/cache/check` | Check Batch |
| `GET` | `/v1/audit/cache/{id}` | Fetch |
| `POST` | `/v1/audit/causal-bounds` | Causal Bounds |
| `GET` | `/v1/audit/causal-bounds/{id}` | Causal Bounds Result |
| `POST` | `/v1/audit/collective-advice` | Create Collective Advice |
| `GET` | `/v1/audit/collective-advice/{id}` | Collective Advice Result |
| `POST` | `/v1/audit/compact-computation` | Compact Computation |
| `GET` | `/v1/audit/compact-computation/{id}` | Compact Computation Result |
| `POST` | `/v1/audit/computation` | Computation |
| `GET` | `/v1/audit/computation/{id}` | Computation Result |
| `POST` | `/v1/audit/counterfactual` | Counterfactual |
| `GET` | `/v1/audit/counterfactual/{id}` | Counterfactual Result |
| `POST` | `/v1/audit/drift` | Drift |
| `GET` | `/v1/audit/drift/{id}` | Drift Result |
| `POST` | `/v1/audit/observation-plan` | Observation Plan |
| `GET` | `/v1/audit/observation-plan/{id}` | Observation Result |
| `POST` | `/v1/audit/observe` | Observe |
| `POST` | `/v1/audit/prediction` | Prediction |
| `GET` | `/v1/audit/prediction/{id}` | Prediction Result |
| `POST` | `/v1/audit/prepare` | Audit Prepare |
| `POST` | `/v1/audit/preview` | Preview |
| `GET` | `/v1/audit/preview/{id}` | Preview Result |
| `POST` | `/v1/audit/pulse/missions` | Freeze |
| `GET` | `/v1/audit/pulse/missions/{id}` | Status |
| `POST` | `/v1/audit/pulse/sessions` | Register Session |
| `POST` | `/v1/audit/pulse/trials` | Freeze |
| `GET` | `/v1/audit/pulse/trials/{trial_id}/evaluation` | Evaluation |
| `GET` | `/v1/audit/pulse/trials/{trial_id}/monitor` | Monitor |
| `GET` | `/v1/audit/pulse/trials/{trial_id}/pool` | Pooled |
| `POST` | `/v1/audit/pulse/trials/{trial_id}/pool` | Contribute |
| `POST` | `/v1/audit/pulse/trials/{trial_id}/pool/revoke` | Revoke |
| `POST` | `/v1/audit/pulse/trials/{trial_id}/sessions` | Attach |
| `GET` | `/v1/audit/pulse/{baseline}/compare/{candidate}` | Compare Sessions |
| `GET` | `/v1/audit/pulse/{baseline}/standardized/{candidate}` | Compare Standardized |
| `GET` | `/v1/audit/pulse/{session_id}/history` | Capability History |
| `POST` | `/v1/audit/pulse/{session_id}/observe` | Record Verified Outcome |
| `GET` | `/v1/audit/pulse/{session_id}/status` | Capability Status |
| `POST` | `/v1/audit/recheck` | Recheck Claims |
| `POST` | `/v1/audit/reevaluation-plan` | Reevaluation |
| `GET` | `/v1/audit/reevaluation-plan/{id}` | Reevaluation Result |
| `POST` | `/v1/audit/signal/feeds` | Register Feed |
| `POST` | `/v1/audit/signal/{feed}/ack` | Ack |
| `POST` | `/v1/audit/signal/{feed}/authority` | Change Authority |
| `GET` | `/v1/audit/signal/{feed}/changes` | Changes |
| `GET` | `/v1/audit/signal/{feed}/cursor` | Cursor |
| `POST` | `/v1/audit/signal/{feed}/observe` | Publish |
| `POST` | `/v1/audit/signal/{feed}/recheck` | Recheck Feed |
| `POST` | `/v1/audit/web` | Create |
| `POST` | `/v1/audit/web/{web}/ack` | Acknowledge |
| `GET` | `/v1/audit/web/{web}/agenda` | Agenda |
| `GET` | `/v1/audit/web/{web}/conclusions` | Read |
| `POST` | `/v1/audit/web/{web}/conclusions` | Publish |
| `GET` | `/v1/audit/web/{web}/history` | History |
| `GET` | `/v1/audit/web/{web}/notices` | Notices |
| `POST` | `/v1/audit/web/{web}/refresh` | Refresh |
| `POST` | `/v1/audit/web/{web}/withdraw` | Withdraw |
| `POST` | `/v1/audit/{id}/certificate` | Export |
| `POST` | `/v1/audit/{id}/check` | Check |
| `POST` | `/v1/audit/{id}/finalize` | Finalize |
| `POST` | `/v1/audit/{id}/revoke` | Revoke |
| `POST` | `/v1/audit/{id}/start` | Start |
| `GET` | `/v1/audit/{id}/status` | Status |

## Sync

| Method | Path | Summary |
|---|---|---|
| `POST` | `/v1/sync` | Mutate |
| `POST` | `/v1/sync/attention` | Request Attention |
| `POST` | `/v1/sync/attention/drain` | Drain |
| `POST` | `/v1/sync/attention/from-preview` | Escalate Preview |
| `POST` | `/v1/sync/attention/policy` | Set Policy |
| `GET` | `/v1/sync/directory/agents/{name}` | Find Agent |
| `GET` | `/v1/sync/directory/capabilities/{capability}` | Find Capability |
| `GET` | `/v1/sync/exchanges/{workspace}` | Discover |
| `POST` | `/v1/sync/exchanges/{workspace}/offers` | Publish |
| `POST` | `/v1/sync/exchanges/{workspace}/offers/{offer_id}/withdraw` | Withdraw |
| `GET` | `/v1/sync/exchanges/{workspace}/{cycle}` | Verify |
| `POST` | `/v1/sync/exchanges/{workspace}/{cycle}/accept` | Accept |
| `POST` | `/v1/sync/flows` | Create Tree |
| `GET` | `/v1/sync/flows/{tree}` | Tree Status |
| `POST` | `/v1/sync/flows/{tree}/ops` | Operate |
| `POST` | `/v1/sync/lifecycle` | Lifecycle |
| `POST` | `/v1/sync/lifecycle/inspect-inventory` | Inspect Inventory |
| `POST` | `/v1/sync/lifecycle/inventories` | Submit Inventory |
| `POST` | `/v1/sync/observations` | Request Observation |
| `GET` | `/v1/sync/observations/{id}` | Observation Status |
| `POST` | `/v1/sync/observations/{id}/collect` | Collect Observation |
| `POST` | `/v1/sync/observations/{id}/validate` | Validate Observation |
| `POST` | `/v1/sync/preview-grants` | Grant |
| `POST` | `/v1/sync/preview-grants/{grant_id}/use` | Use |
| `POST` | `/v1/sync/preview-grants/{grant_id}/withdraw` | Revoke |
| `POST` | `/v1/sync/{workspace}/capabilities` | Register Capability |
| `GET` | `/v1/sync/{workspace}/capabilities/{capability}` | Resolve Capability |
| `GET` | `/v1/sync/{workspace}/inbox` | Inbox |
| `GET` | `/v1/sync/{workspace}/members` | Members |
| `GET` | `/v1/sync/{workspace}/messages` | Messages |
| `POST` | `/v1/sync/{workspace}/reservation-flow` | Reservation Flow |
| `GET` | `/v1/sync/{workspace}/reservations` | Reservations |
| `GET` | `/v1/sync/{workspace}/resolve/{name}` | Resolve Agent |
| `GET` | `/v1/sync/{workspace}/tasks` | Tasks |
| `GET` | `/v1/sync/{workspace}/tasks/{task}` | Status |

## Independence

| Method | Path | Summary |
|---|---|---|
| `POST` | `/v1/independence/analyze` | Analyze |
| `POST` | `/v1/independence/quorum` | Qualify Quorum |
| `GET` | `/v1/independence/{id}` | Provenance Result |

## Topology (experimental)

| Method | Path | Summary |
|---|---|---|
| `POST` | `/v1/topology/fixed-risk` | Fixed Risk |
| `POST` | `/v1/topology/solve` | Schedule |
| `GET` | `/v1/topology/{id}` | Schedule Result |

## Operations

| Method | Path | Summary |
|---|---|---|
| `GET` | `/v1/health` | Health |

## Other

| Method | Path | Summary |
|---|---|---|
| `GET` | `/v1/ready` | Ready |
