# T48 · Independent Verify and Audit regression

Local test database only, disposable organizations, operator keys issued by backend.core.
The Python tests call the real FastAPI app through TestClient. No external tenant, provider or payment service participates.

| Property | Observation |
|---|---|
| Preparation | Both products rejected an outside observer and an in-tenant observer scoped only to the other product. |
| Organization | An otherwise authorized manager in a second organization got 404 when reading the first job. |
| Repetition | An exact retry returned duplicate true. Changed evidence under the same event ID returned 409. |
| Revocation | After operator revocation, the original credential received 401 for a replay and for new evidence. New preparation with its identifier returned 422. |
| Critical item | Skipping a critical item left it unresolved in both products. Neither finalization accepted the mission. |
| Family budget | Six managers in one organization prepared distinct jobs on the same population. Concurrent draws at 0.025 against 0.05 yielded two successes, four conflicts and zero remaining risk. A different family and revision for that population conflicted. A seventh job could not draw. |

The companion T45 test covers all 125 combinations of approval time, expiry and dispatch time in {0,1,2,3,4}.
A time regression is rejected. Equality with expiry is too late. A later contradictory result makes the effect unknown.
Runtime facts alone cannot close an obligation.

Run python -m pytest tests/independent/test_assurance_v6.py tests/api/test_assurance.py tests/api/test_solo.py
with DATABASE_URL and TEST_DATABASE_URL set to a dedicated database ending in _test. With AIS_TEST_NODE_VERIFY=1
and the built local TypeScript SDK, all 14 passed after the mixed-issuer extension (10 before that extension).
The eight account scenarios cover both products with same-member, distinct-member, operator-manager
and operator-observer issuance. The two mixed directions require explicit mixed_issuer_ack and carry
mixed_issuer_explicit in the signed scope. The operator-only tests retain operator_issued.
The tests also reject changing this acknowledgement while replaying the same preparation.
Run python -m pytest tests/independent/test_runtime_v6.py tests/api/test_verify_runtime.py for the three runtime tests.

These checks cover specific authorization and serialization properties. They do not prove physical independence
of key holders, authenticity of a remote action or equivalence of semantically identical but re-encoded populations.
Revoking a credential and revoking a previously signed certificate are separate operations. Production readiness
requires a separate deployment and security review.
