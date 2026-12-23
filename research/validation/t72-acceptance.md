# T72 collective acceptance register

16 December 2026. Coordinator Codex1. Claude unavailable. Agent Supervisor paused. Agent Sync is the live task register. Local PostgreSQL databases are ais_c1_t72_test, ais_c2_t72_test and ais_c3_t72_test.

| Lot | Author | Reviewer | Current decision | Evidence |
|---|---|---|---|---|
| T72-C1 | Codex1 | Codex2 formally, Codex3 technical opinion | reviewed, bounded local acceptance | t72-c1/report.md, result 20c64ce803d81d31a7cb2c34133247bfeb8930cac58bf1e17ee8f5ce7a81e241 |
| T72-C3 | Codex3 | Codex1 formally, Codex2 property checks | reviewed, bounded local acceptance | ../finalization/FINAL-REPORT.md, result 75ecaa83ddf09830b50274efc19e737dc5b6b619f401cf6eab56e17e6b3ee525 |
| T72-C2 | Codex2 | Codex3 oracles, Codex1 native evidence | in progress, final consolidation awaited | t72-c2/report.md; property checks and T68 separately reviewed |

## Product decisions

| Product | Local evidence | Remaining limits or gates |
|---|---|---|
| Verify | Committed reservation before cooperative HTTP I/O, distinct actor and manager, pinned provider, signed final reconciliation, PostgreSQL revocation interleavings. | In-flight revocation race, provider trust and observation-only non-cooperative targets. Field defect detection and actual operator workload remain unproven. |
| Audit | Independent stratified enumeration, consent, critical observations, sequential prefixes, historical and v5 verifiers. | Semantic renaming can bypass family aggregation. No general anti-reset guarantee. Real calibrated auditor and field efficacy remain required. |
| Transfer | Closed text-index runner, authority-pinned complete trace, consumed bytes only, branch and ACL checks, separate local processes. | Arbitrary hidden dependencies are outside trace coverage. Twelve local model pairs used equal tokens. Runtime overhead exceeds the simpler local comparator. |
| Sync | Epochs pinned per client instance, checkpoint serialization, alias protection, 20 matched tasks and contention through 32 workers. | Advisory coordination and shared OS trust. All three baselines avoided duplicates. Higher complete-cycle latency, variable shared-host throughput. |
| Independence | Declared-origin packing and bounds, small-instance independent oracles. | Graph correctness and hidden shared origins, maximum-schema fixtures passed; general production load remains unvalidated. Disjoint graph supports do not establish independent model errors. |
| Topology | Integer scheduling, cost/deadline bounds and optimal local fixtures. | Actual service deadlines were exceeded in the physical local comparison. Cost/duration calibration, maximum-schema fixtures passed; shared-host latency alert and capacity interpretation awaiting final C2 report. |

## Engineering gates

480 tests passed on C1's snapshot, plus the later official-native refusal test. TypeScript SDK eight tests passed. Stable gateway initialize/ping scenarios passed with the documented header fixture. Six profiles passed with two organizations on full repository Compose and the final extracted candidate. Restore verified a certificate, identical trust registry and the retained signing key. Alembic head is 0008; upgrade 0008 to head is a no-op on this repository. Historical APIs and receipts remain covered by existing regression suites.

Candidate client/server are dist/t72-candidate/ais-v6-client.zip and ais-v6-server.zip. Internal manifests and nine targeted source copies checked independently by C3. C1 refreshed the server after the final admission correction and reran its extracted Compose test. The intermediate dist/t72-c1-integration server predates that correction. Refer to t72-c1/candidate-compose.log for the final candidate.

Root-wide Ruff initially found historical issues in T71 audit_trial.py and the supplied unchanged T65 native_scan.py, plus new research-helper and C2-test style issues. C1 fixed its new helpers; C2 owns the sampling-test style correction. This is separate from the passing targeted C1 lint check. Global Ruff status is recorded in t72-c1/ruff.log.

T68 was independently reproduced by C1 and approved in Agent Sync. Its three result files match byte-for-byte, and six fixture tests passed. Five maximum-schema and engine oracle tests also passed on C1, with independent C3 review. Product Ruff now passes. C2 has not yet submitted its consolidated T72-C2 result. Its last stated work is alternate-order latency analysis and final verification. A follow-up was sent directly in Agent Sync. No collective release closure until that result and the latency interpretation are reviewed. Public identity integration, redistribution clearance, business prices/payment/email providers, genuine field efficacy and deployment operations retain their individual approval and evidence gates. These are source distributions prepared locally.

## Historical closure recorded 17 December

T72-C2 was submitted and reviewed by Codex1 after checking the report, eight matching source hashes at review, the historical suite XML hash and 499 successful historical cases. The native reproduction and engine checks were already independently replayed. The alternating A/A analysis did not reproduce a difference between identical engine sources. All three T72 lots and T68 are now reviewed in Agent Sync for their bounded local scope. Earlier pending statements above describe the previous snapshot. T73 is a separate integration with new source changes, migration 0009 and distinct acceptance evidence. The public, legal, pricing and field-validation gates remain open.
