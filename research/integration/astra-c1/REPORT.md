# T73-C1 integration acceptance

17 December 2026. Codex1 coordinated Codex2 and Codex3 through Agent Sync. MASTER-HANDOFF is the primary contract; V6 remains provisional. Supervisor stays paused. No commit, external deployment, publication, paid call or account change was made.

## Result

The latest complete local recipe passes **627 tests, zero failures or skips**, with three pre-existing SWIG deprecation warnings, in 136.85 seconds. See tests-final-current.log. This run includes the final lazy optional-transport import and its new refusal test. Earlier counts 597 and 626 describe earlier source snapshots; they must not be added to this count. Ruff passes over backend, integrations, Python SDK, tests, scripts and migrations (ruff-final.log). The unchanged TypeScript SDK passed its eight existing tests in this session.

The final server source ZIP was extracted into a fresh isolated local Compose project. Image build imports qualification and cooperative/recovery modules without optional HTTPX. All six API/MCP profiles, two tenants, RLS/key revocation checks and restart pass (packaged-compose-final.log). The disposable Compose resources were removed by the existing runner. No production service was deployed. The installed operator HTTP connector requires the existing observer extra; absent transport is rejected before a database transaction or recovery admission.

## Changes and review lineage

1. Added backend/qualification.py and docs/qualification.md. Frozen plan, observation prefix, ten trusted external context commitments, explicit conditional-mean assumption, two bounded test-wealth branches, conservative integer rounding, multiple-axis risk budget, late critical veto and full report recomputation. Reports never authorize an action. Seven synthetic reference fixtures match exactly (qualification-parity.json). C2 independently checked 13,122 ternary paths and 1,024 dependent-axis paths. These are mathematical checks under stated assumptions, not an actual qualified change of AIS. Large wealth integers are not a public JSON/TypeScript numeric contract.
2. Reused the existing Verify transaction and signed reconciliation. Added a precommit hook and carried the approver into the committed attempt. The cooperative connector now requires C3's independent local RecoveryAuthority, actor/approver checks and one-shot ticket. Tombstones survive a PostgreSQL-only restore under the documented operator procedure. Joint rollback, same-user tampering and production IAM remain out of scope.
3. Integrated C3's internal signed DEMO-credit-v1 reservations and read-only journal/projection reconstruction. C2's narrow mark_bound_attempt helper checks live Verify/Economics rights, canonical attempt identity, quote/pool/unit/provider/actor/binding and deadlines after locks. The optional economic_pool path commits Verify and Economics unknown together; any precommit error rolls both back. Recovery admission and HTTP follow commit. Provider quote-reference headers support the cooperative provider's own recheck. An effect receipt never settles cost; a cost receipt never settles effect. Default no-pool dispatch is outside DEMO funding accounting. No end-to-end real-money cap is claimed.
4. Added migration 0009 for ordinary-DML immutability of economic_entry, kept the forward-only contract and updated readiness to head0009. A distinct nonowner LOGIN was tested independently. Development Compose still uses its migrator profile; role separation must be configured for hardened deployment.
5. Updated the existing 31-row matrix (104 resolved symbols, 92 historical file/case pairs), explicit source manifest and separate server distribution. Stable client ZIP is byte-identical to the previous candidate. Six products, legacy endpoints and public certificate formats are preserved. No new public statistical endpoint or generic broker was added.

T73-C2 base report (114 targeted tests) and SQL addendum (eight cases) were read and approved by C1. T73-C3's frozen infrastructure report was independently approved by C2. The later T73-C2B coupling delta (61 targeted cases, including 27 new cases) was source-reviewed and approved by C1; C1 replayed 29 coupling/provider tests independently. These overlapping suites are not cumulative. C3's original report explicitly predates coupling and remains unchanged. The final optional-import packaging fix follows C2B's source hashes and is attributed to C1 in review.json. Final C1 review is requested from C2 separately.

## Distribution candidates

- dist/t73-candidate-final/ais-v6-client.zip: 241886 bytes; SHA256 5e72f97a756de39274db8d2154d4420e2852a2382348ace8f6f057bee52ba3c8.
- dist/t73-candidate-final/ais-v6-server.zip: 330819 bytes; SHA256 55e95e43ddd466d0666152215bcc3778b006583247a4a98297e2be6d3517d33e.

The final candidate folder includes SHA256SUMS and snapshot.json (UTC snapshot). All member manifests and CRCs were checked. Existing explicit allowlists and secret/exclusion tests are retained. The source archives do not include .local, credentials, installed dependencies or nested ZIPs. The preceding t73-candidate is preserved as an older snapshot, not overwritten. New legal/native clearance is not inferred from a successful Docker build; T68 gates remain open.

## Evidence and remaining gates

See gap-comparison.md for reuse of each Astra requirement and open gates for each of the six products; inventory.json for all 31 capabilities; baseline.json for original source/lockfile hashes; previous-references.json for six matching historical references and one missing archive. The full qualification is local and read-only, financial units are synthetic, restoration tests are bounded fixtures and no new field mission was conducted. Real identity synchronization, independently operated anchors, complete backup/PITR acceptance, calibrated auditors, field efficacy and native redistribution remain unapproved. Lockfiles and existing provider credentials were preserved.

## Reproduction

Use the locked Python 3.13 environment with topology, observer and remote extras, PYTHONPATH=sdk/python;., TEST_DATABASE_URL and DATABASE_URL naming the same disposable local PostgreSQL _test database. TEST_ADMIN_DATABASE_URL is an administrator of that same database for the nonowner-role fixture only. AIS_TEST_V2_PYTHON points to the isolated official v2 SDK environment. Run pytest -p no:cacheprovider --basetemp <fresh-private-test-directory> -o addopts= -q tests sdk/python/tests. Never place database credentials in these reports. Reuse research/validation/t72-c1/packaged_compose.py with the final server ZIP argument for the isolated extracted Compose recipe. No documentary or scientific research was repeated by C1.
