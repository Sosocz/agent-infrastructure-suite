// T76-C4: every REST route of the six products is reachable from the TypeScript client.
import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {Client} from "../dist/index.js";

const PRODUCTS = new Set(["verify", "audit", "transfers", "sync", "independence", "topology"]);
const spec = JSON.parse(readFileSync(new URL("../../../schemas/openapi.json", import.meta.url), "utf8"));
const routes = [];
for (const [path, ops] of Object.entries(spec.paths)) {
  if (!path.startsWith("/v1/") || !PRODUCTS.has(path.split("/")[2])) continue;
  for (const method of Object.keys(ops)) routes.push([method.toUpperCase(), path.slice(4).replace(/\{[^}]+\}/g, "*")]);
}

test("TypeScript client reaches every product route", async t => {
  const sent = [];
  t.mock.method(globalThis, "fetch", async (url, options) => {
    sent.push([options.method, new URL(url).pathname.replace(/^\/v1\//, "")]);
    return Response.json({});
  });
  const seen = new Set();
  async function sweep(obj) {
    if (!obj || typeof obj !== "object" || seen.has(obj)) return;
    seen.add(obj);
    const names = new Set();
    for (let p = Object.getPrototypeOf(obj); p && p !== Object.prototype; p = Object.getPrototypeOf(p))
      for (const n of Object.getOwnPropertyNames(p)) names.add(n);
    for (const n of names) {
      if (n === "constructor" || n === "call" || n.startsWith("_") || typeof obj[n] !== "function") continue;
      const size = Math.max(obj[n].length, 3);
      try { await obj[n](...Array(size).fill("x1")); }
      catch { try { await obj[n](...Array.from({length: size}, (_, i) => i ? {} : "x1")); } catch {} }
    }
    for (const [k, v] of Object.entries(obj)) if (!k.startsWith("_")) await sweep(v);
  }
  await sweep(new Client("https://example.org", "test-key"));
  const missing = routes.filter(([m, r]) => {
    const rx = new RegExp("^" + r.replace(/[.+?^${}()|[\]\\]/g, "\\$&").replace(/\*/g, "[^/]+") + "$");
    return !sent.some(([sm, sp]) => sm === m && rx.test(sp));
  });
  assert.deepEqual(missing, []);
  assert.ok(routes.length >= 51);
});
