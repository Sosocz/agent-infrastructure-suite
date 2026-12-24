import assert from "node:assert/strict";
import test from "node:test";

import { executeMission } from "./verify-mission.ts";

test("the sample mission keeps the two keys apart and reports what the API answered", async () => {
  const seen: [string, string][] = [];
  const replies: Record<string, unknown> = {
    prepare: { id: "j1", scope: "s" }, observe: {}, status: { decision: "unknown", unresolved: ["data.csv"] },
    finalize: { decision: "reject" }, certificate: { c: 1 }, check: { signature_valid: true, current_validity: "current" },
  };
  const send = (async (url: URL, init: RequestInit) => {
    const name = url.pathname.split("/").pop()!;
    seen.push([name, (init.headers as Record<string, string>)["X-API-Key"]!]);
    return Response.json(replies[name]);
  }) as unknown as typeof fetch;
  const out = await executeMission("http://api.test", "manager", "observer", "o1", "r1", send);
  assert.deepEqual(seen.filter(([, key]) => key === "observer").map(([name]) => name), ["observe", "observe"]);
  assert.equal(out.steps![1]!.outcome, "unknown · missing data.csv");
  assert.equal(out.steps![2]!.outcome, "reject");
  assert.equal(out.steps![2]!.state, "wait");
});

test("an API refusal is reported, never replaced by a sample result", async () => {
  const send = (async () => new Response("secret detail", { status: 403 })) as unknown as typeof fetch;
  assert.deepEqual(await executeMission("http://api.test", "m", "o", "o1", "r1", send), { error: "The API answered HTTP 403." });
});

test("solo is sent only when declared, and a refusal keeps the API's code", async () => {
  const bodies: unknown[] = [];
  const send = (async (_url: URL, init: RequestInit) => {
    bodies.push(JSON.parse(String(init.body)));
    return Response.json({ detail: "invalid_or_shared_observer" }, { status: 422 });
  }) as unknown as typeof fetch;
  assert.deepEqual(await executeMission("http://api.test", "m", "o", "o1", "r1", send),
    { error: "The API answered HTTP 422 (invalid_or_shared_observer)." });
  await executeMission("http://api.test", "m", "o", "o1", "r2", send, true);
  assert.equal((bodies[0] as { solo?: boolean }).solo, undefined);
  assert.equal((bodies[1] as { solo?: boolean }).solo, true);
});
