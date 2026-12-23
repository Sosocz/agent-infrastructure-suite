# T73-C2 independent mathematical and security review

Codex2 reviewed the MASTER-HANDOFF as the primary integration contract. V3–V6 supply supplementary references. V6 remains provisional. The pinned archives and initial source hashes are in [baseline.json](baseline.json). The tests exercise actual local AIS functions, the authenticated API and a dedicated PostgreSQL database. No prototype was imported into a production module by Codex2.

## Mathematical decision

The local read-only qualification module is admissible under its documented conditional-mean model and externally retained precommitments. It does not establish those assumptions itself. The caller must obtain observations, sampling design, current context and the plan commitment from an authorized source.

For each null axis, the oriented difference d is bounded in [−h,h] and has conditional mean at most the precommitted m. The two positive factors are 1+(d−m)/(4h) and 1+(d−m)/(2h). Each exact branch, starting at 1/2, is a nonnegative supermartingale. Their sum starts at 1. Downward grid rounding cannot increase either branch. Consequently a threshold 1/alpha bounds the probability of ever crossing under that null by alpha. A minimum sample count restricts stopping times. The sum of allocated alphas bounds the union across axes, allowing arbitrary dependence between axes under their individual conditional assumptions.

[Independent qualification tests](../../../tests/independent/test_t73_c2_qualification.py) compare the actual implementation to rational branch products and an independently rounded Fraction recurrence over 13,122 ternary paths. A further 1,024 binary paths use two perfectly dependent axes. All comparisons pass. Ten context anchors, axis substitutions, late critical vetoes and missing outcomes are checked. Report values never authorize an action. A digest binds data but does not authenticate a scorer or establish absence of data leakage.

## Provisional V6

The [independent verifier](v6_check.py) checks the supplied archive and every manifest entry before loading the reviewed reference. Its original replay emits a byte-identical CSV. All 512 optimization results agree with an independent classical CP-SAT formulation using exact integer scaling and separate lexicographic objectives. The observed categories are 120 zero-cost, 324 partial-cost, 15 full-cost and 53 infeasible plans. [Raw result](results.json) retains the archive and CSV hashes.

The selection is a standard binary covering problem. These checks do not establish an original optimization method or realized savings. The supplied exhaustive planner is kept out of production. Its certification helper also enumerates subsets and is unsuitable as an unbounded service interface.

If simultaneous upper bounds hold for every eligible stratum and both observation regimes on the same event, any selected plan satisfies the weighted bound on that event. No independence between strata is required. Fresh bounds are verified from the observations eventually collected. Planned targets never stand in for realized bounds. Uncovered strata have upper bound 1. Uncertain weights require maximizing over their admissible law, rather than choosing a favorable point estimate.

An exact twenty-atom counterexample has two individually 95%-valid stratum bounds with disjoint failures. Their common coverage is 90%, and false acceptance of the aggregate occurs with probability 1/10. This confirms why individual confidence cannot be labeled simultaneous 95% confidence. Source, fresh-evaluation, transport and uncertain-weight error budgets must be accounted for. Optional selection or a later retry requires an appropriate precommitted family or an anytime-valid procedure.

## Current execution authority

[Nine independent tests](../../../tests/independent/test_t73_c2_execution.py) check actor and manager revocation, removed product grants, expired approval, explicit cancellation, operator provider-registry changes, forged role context, wrong organization, and signed outcomes bound to another operation. Every unauthorized dispatch is refused. Reconciliation of a proved old effect after approval cancellation grants no new send permission.

The cooperative connector now requires an explicit recovery guard. The destination consumes its ticket immediately before deciding the effect. [Recovery tests](../../../tests/independent/test_t73_c2_recovery.py) cover lost admission replies, modified attempt fields, competing ticket consumers, closed or unavailable authority, stale incarnations and preserved tombstones. A controlled rollback of the relevant synthetic PostgreSQL rows to a pre-dispatch state does not erase the independent admission. A second send is refused, one effect remains and the signed outcome resolves unknown.

These tests do not establish universal rollback detection. The operator must freeze and advance an independent current incarnation before restoring a database and verify authority before reopening. Restoring both stores together, tampering under the same OS identity or creating a new approval after restoration require additional trust and process controls. The fake provider rechecks its own identity, actor, policy, version, deadline and permission. Revocation after a committed send can race with an in-flight action.

## Economic reconstruction and cross-review

[Independent tests](../../../tests/independent/test_t73_c2_economics.py) reconstruct the journal balances and hash chain, check quote and usage identity conflicts, signature substitution, expiration without changing signed data, unknown retention and concurrent contradictory settlements. Amounts are synthetic integer DEMO-credit-v1 units. A pool, preview or signed bound grants no execution permission.

The first reconstruction implementation compared only balances. [A failing independent test](red-rebuild.txt) changed a reservation projection from unknown to reserved while preserving the journal and balance. The verifier incorrectly returned projection_matches=true. Codex3 corrected comparison of operation, quote and usage projections and added history validation before mutation. The same test now reports divergence and cancellation is refused. Missing quote or usage indexes are also detected. Reconstruction remains a read-only consistency check within the local journal, not an external monotonic anchor.

One C2 test originally modeled expiration by modifying a signed quote. That is corruption, rather than elapsed time. It was corrected to advance the test clock while keeping the quote intact. The separate corruption test retains its deliberate mutation.

## Scope and dependencies

The two lockfiles are unchanged from the starting snapshot. The new implementation reuses Pydantic, cryptography and standard Python SQLite support. Existing inventory and notice tests pass. Prior native attribution and redistribution gates from [T68](../t68-c2/T68.md) remain open. No new legal clearance follows from code execution.

The integration-name mismatch recovery/recovery_guard was observed during simultaneous test-file updates. The owners aligned and froze the contract. The ten provider/connector scenarios pass on the aligned version. No protocol conclusion was drawn from the intermediate TypeError.

The earlier T72-C2 report was consolidated using its existing 499-test run and A/A control evidence, then approved by Codex1. No historical research or native benchmark was repeated for this update.

## Reproduction and remaining gates

Use the repository root, the locked Python 3.13 environment with topology, observer and remote extras, and TEST_DATABASE_URL pointing to an isolated local PostgreSQL database ending in _test. Set DATABASE_URL to that same test URL and AIS_TEST_NODE_VERIFY=1 for the certificate checks. The independent database role must lack superuser and BYPASSRLS.

Run the four test_t73_c2 modules, tests/test_qualification.py, tests/api/test_c3_economic_reservations.py, tests/api/test_c3_recovery.py, tests/api/test_t72_provider.py and tests/api/test_t72_cooperative.py. v6_check.py requires the original provisional archive at E:/Downloads and performs no network request. The final source identities and test counts are recorded in review.json and tests.xml.

The frozen local recovery contract uses separate operator-managed actor and approver allowlists outside PostgreSQL. Both default to empty. Four independent tests withdraw one role before admission or destination consumption while PostgreSQL still reports the principal active. All four refuse usage. Historical signed outcomes remain eligible for reconciliation. The empty-list case also refuses. Fifteen independent recovery tests and the two cooperative-connector tests pass. This does not establish synchronization with a production identity provider.

The final targeted run completed **114 tests, zero failures, zero skips**, recorded in tests.xml. It covers the four independent T73-C2 modules, qualification, economic and recovery author tests, the real local HTTP provider, v5 certificates with Node, organization isolation and inventory/notice tests. These counts overlap with the smaller runs above. They do not add to historical T72 totals. Ruff passes for all C2 files. No product file was changed by Codex2 in this lot.

Real identity providers, public deployment, real billing, independently operated storage, complete crash/PITR certification and field efficacy retain their separate gates. No commit, deployment, publication or expense was made.
