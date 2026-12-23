# Accounts, platform credits and local payment testing

The portal uses the account API for signup, email verification, key issuance and revocation, password changes, usage, credit balances and plan changes. Machine operations keep their API-key roles. Account sessions never become observer credentials.

Migration 0010 adds platform-credit balances, append-only entries and local-test checkouts. Apply migrations with the existing migrator and rerun `python -m backend.admin grant-runtime ROLE` for the dedicated runtime role. Keep schema ownership outside the runtime. Never downgrade the journal.

## Enable request credits

The existing `AIS_PLANS_FILE` accepts an optional `credit_costs` object per plan. Without the object, behavior remains request-quota based. With the object present, an omitted product costs one credit, an explicit integer gives its cost, and zero explicitly makes it free. Use the actual API meter names including `transfers` and `missions`. Existing monthly quotas still apply.

The debit, product writes and request counter commit together. Insufficient credit returns HTTP 402 and rolls the transaction back. A replay recognized by the product preserves its original credit debit. A new request identity is a new operation. Account-plane reads remain unmetered.

Platform credits are a unit of service admission. The synthetic external-provider DEMO reservation ledger has its own purpose and unit.

## Test a purchase without moving funds

Use only a loopback PostgreSQL database whose name ends in `_test`. Set `AIS_DEV_MODE=1`, `AIS_PAYMENT_MODE=local_test` and `AIS_TEST_BILLING_FILE` to an operator-owned JSON file. The file contains test values:

```json
{"credits":{"starter-test":{"credits":100,"amount_micros":1000000}},
 "subscriptions":{"team":{"credits":1000,"amount_micros":5000000}}}
```

These amounts are simulation fixtures. They define no public selling price. The target subscription plan must already exist in AIS_PLANS_FILE. Restart the test API after changing configuration.

A verified organization owner can use the portal's Usage & billing page, or these API calls with the owner's account session:

- GET /v1/orgs/{org}/credits
- GET /v1/orgs/{org}/credits/history (admin or owner, offset/limit pagination)
- GET /v1/orgs/{org}/billing/test-catalog (owner)
- POST /v1/orgs/{org}/billing/checkouts with request_id, kind (credits or subscription), selection
- GET /v1/orgs/{org}/billing/checkouts (admin or owner, offset/limit pagination; recover pending orders)
- POST /v1/orgs/{org}/billing/checkouts/{id}/simulate with outcome (paid or declined)

Amounts and credit quantities come from the server catalogue. The owner cannot submit an arbitrary amount. Repeated settlement is idempotent and a conflicting terminal outcome returns 409. A declined checkout grants nothing. A paid subscription switches the test plan and grants its configured credits once. Existing counters and balances survive a plan change. Recurring invoices, cancellations at a future date, refunds and chargebacks need an external billing integration.

## External payment sandbox gate

Stripe's official SDK and subscription samples are the intended integration references. Its sandbox supports simulated payments without moving funds. The local simulator above never contacts Stripe.

Before adding an external adapter, supply a dedicated sandbox identity and test credentials through the operator secret store. The adapter must reject live keys and live events, preserve durable request IDs, verify webhook signatures on the raw body with the official SDK, bind customer/session/organization/amount/currency and precommitted order, and atomically deduplicate fulfillment. A browser success redirect is insufficient evidence of payment. Late, duplicate and out-of-order events, refunds after spent credits and subscription renewals require separate acceptance tests. No external Stripe checkout or webhook is claimed as implemented by the local simulator.

References consulted 19 December 2026. [Stripe sandbox testing](https://docs.stripe.com/testing), [official Python SDK](https://github.com/stripe/stripe-python), [subscription samples](https://github.com/stripe-samples/subscription-use-cases), [webhook verification](https://docs.stripe.com/webhooks?lang=python).

