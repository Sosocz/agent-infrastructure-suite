import test from "node:test";
import assert from "node:assert/strict";
import {Client} from "../dist/index.js";

test("Flow grants, lease exchanges and Pulse monitor preserve scope", async t => {
  const calls = [];
  t.mock.method(globalThis, "fetch", async (url, opts) => {
    const u = new URL(url);
    calls.push([opts.method, u.pathname.slice(4) + u.search, opts.body && JSON.parse(opts.body)]);
    return Response.json({ok:true});
  });
  const api = new Client("https://example.org", "test-key");
  const offer = {request_id:"offer", resource:"data/x", epoch:1, wants:["y","z"]};
  const spec = {request_id:"consent", tree:"a".repeat(64), node:"work", epoch:3,
    beneficiary:"b".repeat(32), preview_id:"c".repeat(64), alternative:"a", scenario:"s",
    expires_at:"2030-01-01T00:00:00Z"};
  await api.grantPreviewState(spec);
  await api.usePreviewGrant("grant");
  await api.revokePreviewGrant("grant");
  await api.publishResourceOffer("ws",offer);
  await api.discoverExchangeCycle("ws");
  await api.acceptExchange("ws","cycle");
  await api.verifyExchangeCompletion("ws","cycle");
  await api.withdrawResourceOffer("ws","offer");
  await api.trialMonitor("trial","a/b","x:y");
  assert.deepEqual(calls.map(c=>c.slice(0,2)),[
    ["POST","sync/preview-grants"],["POST","sync/preview-grants/grant/use"],
    ["POST","sync/preview-grants/grant/withdraw"],["POST","sync/exchanges/ws/offers"],
    ["GET","sync/exchanges/ws"],["POST","sync/exchanges/ws/cycle/accept"],
    ["GET","sync/exchanges/ws/cycle"],["POST","sync/exchanges/ws/offers/offer/withdraw"],
    ["GET","audit/pulse/trials/trial/monitor?arm=a%2Fb&stratum=x%3Ay"]
  ]);
  assert.deepEqual(calls[0][2],spec);
  assert.deepEqual(calls[3][2],offer);
  assert.throws(()=>api.acceptExchange("ws","../offer"));
  assert.throws(()=>api.usePreviewGrant("grant/sub"));
});
