# T72-C1 integration review

Status: submitted for independent review. Supervisor remains paused. Local test resources only.

## Changes

- API capabilities now attest the authenticated key organization. The tenant MCP bridge requires equality with the OAuth grant on every tool listing and invocation, in addition to key ID, role and single product. The crossed-organization MockTransport case is refused. C2 additionally checked the real API with two PostgreSQL organizations and membership/key removal.
- The operator-provisioned cooperative Verify connector pins provider identity/key, action/target, version and policy. It calls the existing transaction protocol and commits unknown before one HTTP call. Attempts carry the approved expiry. Manager and actor transactions remain distinct. C3 supplied an independent HTTP provider process with its own durable effects ledger. C2 reviewed the commit/revocation schedules and invalid commitments.
- Meter and journal share one PostgreSQL timestamp, explicitly written into usage_log or console_log. UTC periods for precheck and usage use PostgreSQL too. Plan rows are locked for reading during entitlement validation and metering. C2 found a plan-removal/replay race across admission commit; a second precheck now validates the new transaction for machine and console writes.
- Billing previews expose optional per-product units/prices and quantities. Prices default to null. Product estimates are separate from the historical subscription total, with no automatic double charging. This remains a preview and needs an operator-selected commercial policy.
- Distribution includes the Transfer resume adapter in the client and the cooperative connector in the server. OpenAPI, certificate schemas and generated API reference were refreshed. Existing stable/v2 contracts remain separate.

## Executed evidence

- final-tests.log: 480 passed in 116.54 seconds, tests and Python SDK, including isolated SDK v2 matrix. Three upstream SWIG deprecation warnings. Test collection preceded addition of the official native refusal test, which passed separately.
- test_t72_native.py: official MCP client with authentication but no injected Origin is refused with HTTP 403 by the private profile. Local native policy and public IdP integration remain unvalidated.
- SDK TypeScript: eight tests passed with Node 24.19.0. Targeted Ruff checks passed for C1 changed source/tests.
- baseline-period.log: the clock-skew regression fails against backend sources from AIS-CHATGPT-REVIEW.zip and passes on the corrected source. The regression offsets Python by 70 days.
- C2 billing tests plus C1 billing tests: five passed, including crossing December/January, timezone offset, successful replay and a removed plan after admission. C2 independently reported eight OAuth/period tests passing and nine Verify property tests passing.
- C3 integration tests: 23 passed on C1's ais_c1_t72_test, including real provider process, lost responses before and after effect, definitive refusal and repeated reconciliation. The local adapter's committed-unknown/no-retry test passed separately.
- compose.log: full repository Compose with API, PostgreSQL and dashboard, six profiles and two organizations, RLS checks, revocation and container replacement passed.
- packaged-compose.log: extracted intermediate server ZIP passed six profiles, two organizations, RLS and restart. candidate-compose.log records the refreshed candidate after the final core correction.
- restore.log: pg_dump and pg_restore through the existing PostgreSQL 17 image into a new local _test database. Signed certificate verifies against the restored identical trust registry. Retained operator key reloads through the restored registry and verifies a fresh signature. Private keys and backup stay under .local.
- migrations.log: a separate local database upgraded to revision 0008 and then head successfully. No database migration was necessary for C1's additive API fields or timestamp writes.
- mcp-conformance.log: the official server-initialize and ping scenarios each passed one check on the local gateway harness. That harness injects credentials and Origin. These two scenarios establish their limited transport scope. The native refusal test exercises the unmodified official client separately.

## Distribution and unresolved gates

Candidate source ZIPs are in dist/t72-candidate. The client hash is 5e72f97a756de39274db8d2154d4420e2852a2382348ace8f6f057bee52ba3c8. The server hash is 9c9cbe8931acfe1f65bdabfb34fa14219ff95ff02fed131883522e6f012f0ec4. Older archives are retained. The candidate is local source distribution pending collective review, not public release approval.

The fake provider demonstrates a cooperative protocol under the stated trust assumptions. A live action can race with revocation after commit. Unknown remains unresolved until trustworthy provider evidence. Non-cooperative destinations support observation. Alias-semantic risk grouping, native provenance and license clearance, genuine field efficacy, maximum-load capacity, public IdP, email/payment providers and a commercial pricing policy retain their individual acceptance gates. C2 and C3 report their findings independently. No claim of global exactly-once execution, production OAuth readiness or measured commercial ROI follows from these local checks.
