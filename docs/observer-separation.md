# Verify and Audit observer separation

Prepare with a manager key scoped to `verify` or `audit`. Set `observer` to a public observer key ID belonging to the same organization with the same product grant. Keep the observer secret in a separate runner. Never grant the producing agent an account session, manager credential or observer secret.

| Signed scope.separation | Meaning at preparation |
| --- | --- |
| distinct_member | Different recorded member IDs created the two keys. This cannot establish independence of people, devices, organizations or evidence. |
| same_member_explicit | One member created both keys and supplied the JSON boolean `solo: true` at preparation. |
| mixed_issuer_explicit | Exactly one key has a recorded member. The manager acknowledged this combination with the JSON boolean `mixed_issuer_ack: true`. |
| operator_issued | Both keys lack recorded members on new requests. Earlier receipts may have only one such key. No inference about organizational independence is possible. |

The mixed case requires the acknowledgement whichever role the operator issued. The manager acknowledges the key origins only. This cannot establish that an operator verified the people involved. The server rejects the flag when true for any other pairing. Retrying an accepted request with a changed acknowledgement is a conflict. Historical retries return the archived response without reclassification.

The default rejects two keys created by the same member. Only that case accepts solo mode. Both keys must always have different roles. Statistical authorization remains a separate explicit decision before a draw.

## Solo example

For a local exercise, create two keys in one verified account, one manager and one observer. With the manager call `ais_verify_prepare` or POST `/v1/verify/prepare` with this synthetic manifest.

```json
{"request_id":"run-1","revision":"r1","observer":"<public-key-id>","solo":true,
 "criterion_sha256":"<sha256-of-fixed-rule>","artifacts":{"a":"<sha256-of-file>"}}
```

Archive the returned ID and full scope at the trusted caller. Give the observer the scope and ID, the authorized file and rule. Use `ais_verify_observe` with an event carrying that scope, a stable event ID, the job ID and the results checked by the runner. Use the manager to read status, finalize and export the certificate. The producer's self-report cannot serve as this observation. Missing or contradictory evidence can produce a signed refusal.

New Verify and Audit decisions use DSSE v3 (exhaustive) and v4 (statistical), respectively. Both sign the public observer ID and separation in the scope. Python and TypeScript offline verifiers require the expected full scope from a trusted source. Check the decision and current revocation status separately. Earlier envelopes retain their v1/v2 formats and carry no new separation claim.

Reproduce the two products and both self-service cases on the dedicated test database with `npm run build -w sdk/typescript`, then `AIS_TEST_NODE_VERIFY=1 python -m pytest tests/api/test_solo.py`. These tests use isolated signing keys and synthetic inputs.
