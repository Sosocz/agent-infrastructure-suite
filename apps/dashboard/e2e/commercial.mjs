/** Run against a dedicated loopback AIS development API. No credentials printed or persisted. */
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { EXAMPLES, executeDemo } from "../lib/playground.ts";

const base = process.env.AIS_COMMERCIAL_TEST_API;
if (!base || !["127.0.0.1", "localhost", "::1", "[::1]"].includes(new URL(base).hostname)) {
  throw new Error("Set AIS_COMMERCIAL_TEST_API to the dedicated loopback development API.");
}
let token, org;
const created = [];
async function api(method, path, body, expected = 200) {
  const response = await fetch(new URL("/v1/" + path, base), { method, redirect: "error",
    headers: { "Content-Type": "application/json", ...(token ? { Authorization: "Bearer " + token } : {}) },
    body: body === undefined ? undefined : JSON.stringify(body), signal: AbortSignal.timeout(15000) });
  assert.equal(response.status, expected, method + " " + path + " returned HTTP " + response.status);
  return response.json();
}
try {
  const signup = await api("POST", "account/signup", { email: "commercial-" + randomUUID() + "@example.test",
    password: randomUUID() + randomUUID(), organization: "C3 commercial test" });
  token = signup.session_token;
  org = signup.organization.id;
  assert.ok(signup.email_verification.token, "This test requires an isolated API with AIS_DEV_MODE=1");
  await api("POST", "account/verify-email", { token: signup.email_verification.token });
  const initialWallet = await api("GET", "orgs/" + org + "/credits");
  if (initialWallet.enabled) {
    const catalogue = await api("GET", "orgs/" + org + "/billing/test-catalog");
    const selection = Object.keys(catalogue.credits)[0];
    assert.ok(selection, "The local test catalogue must contain a credit pack");
    const checkout = await api("POST", "orgs/" + org + "/billing/checkouts",
      { request_id: randomUUID(), kind: "credits", selection });
    for (let replay = 0; replay < 2; replay++)
      await api("POST", "orgs/" + org + "/billing/checkouts/" + checkout.id + "/simulate", { outcome: "paid" });
    const funded = await api("GET", "orgs/" + org + "/credits");
    assert.equal(funded.granted, checkout.credits);
  }
  const plans = await api("GET", "plans");
  assert.equal(plans.free.monthly_price_micros, null);
  const schemaResponse = await fetch(new URL("/openapi.json", base));
  const schema = await schemaResponse.json();
  const observations = [];
  for (const [product, spec] of Object.entries(EXAMPLES)) {
    assert.ok(schema.paths["/v1/" + spec.path]?.post);
    const key = await api("POST", "orgs/" + org + "/api-keys",
      { name: "playground-" + product, role: "manager", modules: [product] });
    created.push(key.id);
    const payload = JSON.stringify({ request_id: randomUUID(), ...spec.body });
    const first = await executeDemo(base, key.key, product, payload);
    assert.equal(first.status, 200);
    const repeated = await executeDemo(base, key.key, product, payload);
    assert.equal(repeated.status, 200);
    assert.deepEqual(JSON.parse(first.output), JSON.parse(repeated.output));
    const conflict = await executeDemo(base, key.key, product,
      JSON.stringify({ ...JSON.parse(payload), ...(product === "topology" ? { budget: 0 } : { failed: ["document-a"] }) }));
    assert.equal(conflict.status, 409);
    const foreign = await executeDemo(base, key.key, product === "topology" ? "independence" : "topology", payload);
    assert.equal(foreign.status, 403);
    await api("DELETE", "orgs/" + org + "/api-keys/" + key.id);
    const revoked = await executeDemo(base, key.key, product, payload);
    assert.equal(revoked.status, 401);
    observations.push({ product, status: first.status, replay: true, conflict: 409, wrong_scope: 403,
      revoked: 401, elapsed_ms: first.elapsedMs });
  }
  const usage = await api("GET", "orgs/" + org + "/usage");
  assert.equal(usage.requests, 2);
  assert.deepEqual(usage.by_product, { independence: 1, topology: 1 });
  const bill = await api("GET", "orgs/" + org + "/billing/preview");
  assert.equal(bill.status, "prices_not_configured");
  assert.equal(bill.total_micros, null);
  assert.equal(bill.product_lines.length, 2);
  const wallet = await api("GET", "orgs/" + org + "/credits");
  if (wallet.enabled) assert.equal(wallet.consumed, (wallet.costs.independence ?? 1) + (wallet.costs.topology ?? 1));
  console.log(JSON.stringify({ registration: true, verified: true, observed: observations,
    metered_requests: usage.requests, credits_consumed: wallet.consumed, prices: bill.status, api_operations: Object.values(schema.paths)
      .reduce((n, path) => n + Object.keys(path).filter(k => ["get", "post", "put", "patch", "delete"].includes(k)).length, 0) }, null, 2));
} finally {
  if (token) {
    for (const id of created) await api("DELETE", "orgs/" + org + "/api-keys/" + id);
    await api("POST", "account/logout");
  }
}

