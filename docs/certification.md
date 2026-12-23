# Certification

Two guarantees exist and are never mixed:

| | Exhaustive (default) | Statistical (opt-in) |
|---|---|---|
| What is checked | every item needs its own observer proof | a random sample drawn in a committed order |
| Guarantee | exact: coverage is counted, not estimated | the probability of certifying a false coverage claim is at most `risk_limit` |
| When chosen | always, unless the contract says otherwise | in the contract, **before** the mission starts; cannot be changed later |
| Critical items | proved one by one | still proved one by one; never sampled |
| Signed format | certificate v1 (`checks.coverage`) | certificate v2 (`checks.sample_audit` + `guarantee`) |

## Statistical certification (R15)

```json
POST /v1/contracts
{"job_id": "…", "minimum_coverage": "0.95",
 "certification": {"mode": "statistical", "risk_limit": "0.05"}}
```

Requirements: `minimum_coverage` below 1, `risk_limit` in (0, 0.2], non-critical items of weight 1 (weighted
sampling is not supported). Optional `prior` (two positive integers, default `[1, 1]`).

1. The agent works and reports as usual.
2. The manager calls `POST /v1/contracts/{id}/audit/start`. The server draws a 32-byte seed, publishes its
   digest and freezes the mission: agent events are refused from then on, so the agent cannot react to the
   sample. The audit order is `SHA-256(seed ‖ item)`.
3. `GET /v1/contracts/{id}/audit?next=20&unit_cost_micros=…` returns the next items to check in order and,
   with a unit cost, the planned number of checks and its cost.
4. The observer checks items **in that order** and records proofs. A proof out of order does not count until
   every earlier item is checked. `failed`, `impossible_for_epoch` and contradictory proofs count as defects;
   an item left `skipped` has no verdict and stops the audit at its position until it is checked.
   **Labels are final**: once an observer has recorded a verdict for a non-critical item (before or after the
   freeze), a different verdict for that item — `failed` then `success`, another digest, or two verdicts in
   one batch — is refused with HTTP 409 `audit_label_fixed` and the whole batch is rolled back. Re-sending the
   same event is idempotent. The guarantee below assumes fixed labels: if a defect could be repaired after
   being drawn, a certificate could be bought by re-checking until the sample looks clean.
5. The audit state is `continue`, `certified` (statistical guarantee), `proved` or `refuted` (exact, every
   item settled). At closure, `continue` becomes the violation `sample_audit_incomplete` and `refuted` the
   violation `sample_audit_refuted`.

Method: prior-posterior-ratio confidence sequence for sampling without replacement (Waudby-Smith & Ramdas),
which stays valid when the auditor looks at the result after every check. Example, computed exactly: 200
items, `minimum_coverage` 0.95 (at most 10 defects tolerated), `risk_limit` 0.05 → 98 consecutive clean
checks certify; 97 do not.

What the guarantee covers, and what it does not:

- **One audit.** `risk_limit` bounds the probability that *this* audit certifies a false claim. It is not a
  bound across audits: auditing the same population again after a failed or unfinished audit spends new risk.
  Example, computed exactly (100 items, at most 9 defects claimed, 10 real defects, `risk_limit` 0.05,
  prior `[1, 1]`): 0.294 % per audit, 5.73 % that at least one of 20 independent audits certifies; with prior
  `[1, 9]`: 2.18 % and 35.6 %. Never replace an `unknown` or `refuted` audit by a new draw without recording it.
- **The whole population, not each item.** "At most 9 defects among 1,000" says nothing about a chosen subset
  of 10 items: all 9 defects may be in it. A subset inherits only the absolute bound, and only if unchanged.
- **Fixed artifacts.** The freeze stops agent events and label changes in AIS; it does not freeze files or
  systems outside AIS. Check the same bytes (digest) that the population was frozen with. With a campaign
  manifest (`/v1/audit/prepare`) the API refuses a proof whose digest differs from the manifest; a changed
  file therefore stays without a verdict.
- **Campaign budget.** A campaign spends its `risk_limit` at every draw and refuses a draw once the budget is
  spent (`risk_budget_exhausted`), whatever the earlier outcomes: the probability that any draw of the
  campaign certifies a false claim is at most the budget. The same exact population (criterion and every
  digest) cannot be attached to another campaign; a population that differs by one item or one byte can.
- **Checks you trust.** The statistics assume each check is correct. A wrong checker gives a wrong
  certificate with a valid signature; a signature proves origin, not truth.

## Certificates

`GET /v1/jobs/{id}/certificate` returns the evidence report (not signed). `POST
/v1/jobs/{id}/certificate/export` returns a **DSSE envelope signed with Ed25519** over canonical JSON claims:
organization, mission, scope, digests of the contract, manifest, snapshot and evidence, decision and checks,
coverage bounds, cost bounds.

- v1: media type `application/vnd.ais.mission-certificate+json`, schema `ais.mission-certificate/1`.
- v2: media type `application/vnd.ais.mission-certificate.v2+json`, schema `ais.mission-certificate/2`,
  with a `guarantee` object (method, risk limit, prior, population, tolerance, checked, defects, state, seed
  digest).

Verifiers reject a v2 body under the v1 type and vice versa, a v1 certificate carrying a sample audit, a v2
certificate claiming exact coverage, and any `guarantee` inconsistent with its own counts.

### Verify offline (TypeScript)

```ts
import { verifyCertificateOffline } from "@ais/sdk";
const result = await verifyCertificateOffline(envelope, trustRegistry, {
  organization: "org_…", job_id: "…", scope: null,
});
// result.signature_valid, result.claims, result.key_state, result.current_validity
```

The trust registry lists, per organization, the Ed25519 public keys and their state (`active`, `retired`,
`revoked`). A retired key keeps old certificates valid; a revoked key marks them as revoked. Online
verification: `POST /v1/jobs/{id}/certificate/verify`. Revocation: `POST /v1/jobs/{id}/revoke-certificate`.

The registry of an organization is served by `GET /v1/orgs/{org}/trust` (member session) and by the
operator command `python -m backend.admin trust-export <org>`. With the platform issuer
(`AIS_SIGNING_KEY_DIR`, see [Self-hosting](self-hosting.md)) every organization, including one created a
minute ago by sign-up, trusts the active platform key without any manual step.
## Plan targeted reevaluation

Use Audit with a manager key. Call `ais_audit_reevaluation_plan` or POST `/v1/audit/reevaluation-plan`:

```json
{
  "request_id": "reevaluate-v2",
  "cap_ppm": 200000,
  "strata": {
    "unchanged": {"mass_ppm": 500000, "transported_upper_ppm": 100000, "fresh_target_ppm": 100000, "cost_micros": 900},
    "new": {"mass_ppm": 500000, "fresh_target_ppm": 200000, "cost_micros": 70}
  }
}
```

Masses must sum to 1,000,000. All conditional upper bounds and targets are in parts per million.
A missing transported bound is conservatively treated as 100%. The planner selects inspection targets to
minimize declared cost. Here the new stratum costs 70 micros, and meeting its target would give an aggregate
loss bound of 0.15 if all bounds were valid simultaneously. The planner uses integer arithmetic and a
fractional knapsack lower bound. If installed, CP-SAT can close the cost gap. Check `status` and
`cost_lower_bound_micros`; a feasible result can have a nonzero cost gap.

These are conditional targets for a future evaluation. Obtain fresh observations with the authorized sampling
procedure, validate the transported and fresh bounds together, account for their risk, and check critical
items individually. This endpoint neither advances a draw nor creates a certificate. An infeasible result
means the supplied targets cannot meet the cap. Retrieve a stored plan with `ais_audit_reevaluation_result`,
or retry the original request unchanged.
