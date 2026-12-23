import assert from "node:assert/strict";
import test from "node:test";
import { executeDemo } from "./playground.ts";

const key = "ais_" + "a".repeat(43);
const body = JSON.stringify({ request_id: "example-1", graph: {}, origins: {}, evidence: ["e"] });

test("only fixed analytical destinations receive the supplied credential", async () => {
  let count = 0;
  const send: typeof fetch = async (url, opts) => {
    count++;
    assert.equal(String(url), "http://127.0.0.1:8000/v1/independence/analyze");
    assert.equal((opts?.headers as Record<string, string>)["X-API-Key"], key);
    assert.equal(opts?.redirect, "error");
    assert.equal(opts?.cache, "no-store");
    return Response.json({ result: { lower_bound: 1 } });
  };
  assert.equal((await executeDemo("http://127.0.0.1:8000", key, "independence", body, send)).status, 200);
  for (const product of ["__proto__", "constructor", "../account/signup", "http://external/"]) {
    assert.ok((await executeDemo("http://127.0.0.1:8000", key, product, body, send)).error);
  }
  assert.equal(count, 1);
});

test("invalid inputs do not reach the network", async () => {
  const never: typeof fetch = async () => { throw new Error("network must not run"); };
  for (const input of ["[]", "null", "{}", "{", " ".repeat(16385)]) {
    const result = await executeDemo("http://localhost", key, "topology", input, never);
    assert.match(result.error ?? "", /JSON/);
  }
  assert.match((await executeDemo("http://localhost", "wrong", "topology", body, never)).error ?? "", /key/);
});

test("upstream errors never echo the submitted key or raw validation payload", async () => {
  for (const status of [401, 403, 409, 422, 429, 503]) {
    const result = await executeDemo("http://localhost", key, "topology", body,
      async () => Response.json({ detail: key }, { status }));
    assert.equal(result.status, status);
    assert.ok(result.error);
    assert.ok(!JSON.stringify(result).includes(key));
    assert.equal(result.output, undefined);
  }
});

test("a lost response asks the caller to preserve its operation identity", async () => {
  const result = await executeDemo("http://localhost", key, "topology", body,
    async () => { throw new Error("disconnected"); });
  assert.match(result.error ?? "", /committed/);
  assert.match(result.error ?? "", /same request_id/);
});

