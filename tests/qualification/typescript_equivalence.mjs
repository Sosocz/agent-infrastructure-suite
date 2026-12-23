// Does the TypeScript client emit, byte for byte once decoded, requests that the real API accepted?
//   node tests/qualification/typescript_equivalence.mjs replay.jsonl.* > typescript.json
// The files come from replay_isolation.py: rows `sample` hold requests answered 2xx on PostgreSQL.
// For every client method, arguments are searched among the values of a recorded request until the
// method sends exactly the same method, path, query and body. A method without a match is listed.
import {readFileSync} from "node:fs";
import {isDeepStrictEqual} from "node:util";
import {Client} from "../../sdk/typescript/dist/index.js";

const samples = [];
for (const file of process.argv.slice(2))
  for (const line of readFileSync(file, "utf8").split("\n")) {
    if (!line.includes('"who": "sample"')) continue;
    const row = JSON.parse(line);
    let body = null;
    try { body = row.body ? JSON.parse(row.body) : null; } catch { continue; }
    samples.push({method: row.method, route: row.route, path: row.path, body,
      query: Object.fromEntries(new URLSearchParams(row.query))});
  }

let sent;
globalThis.fetch = async (url, options) => {
  const target = new URL(url);
  if (!sent) sent = {method: options.method ?? "GET", path: target.pathname,
    query: Object.fromEntries(target.searchParams),
    body: options.body ? JSON.parse(options.body) : null};
  return Response.json({});
};
const emitted = async (target, name, args) => {
  sent = undefined;
  try { await target[name](...args); } catch { /* the stub answers {} */ }
  return sent;
};
const same = (a, b) => a && a.method === b.method && a.path === b.path &&
  isDeepStrictEqual(a.query, b.query) &&
  (isDeepStrictEqual(a.body, b.body) || (empty(a.body) && empty(b.body)));
const empty = v => v === null || (typeof v === "object" && Object.keys(v).length === 0);

const methods = [], seen = new Set();
(function walk(object, prefix) {
  if (!object || typeof object !== "object" || seen.has(object)) return;
  seen.add(object);
  for (let p = Object.getPrototypeOf(object); p && p !== Object.prototype; p = Object.getPrototypeOf(p))
    for (const name of Object.getOwnPropertyNames(p))
      if (name !== "constructor" && name !== "call" && !name.startsWith("_") && typeof object[name] === "function")
        methods.push([object, name, prefix + name]);
  for (const [key, value] of Object.entries(object)) if (!key.startsWith("_")) walk(value, prefix + key + ".");
})(new Client("https://example.org", "test-key"), "");

const snake = name => name.replace(/[A-Z]/g, c => "_" + c.toLowerCase());
const bytes = v => typeof v === "string" ? Uint8Array.from(Buffer.from(v, "base64")) : undefined;
const number = v => /^-?\d+$/.test(v ?? "") ? Number(v) : v;
function parameters(fn) {
  const text = fn.toString(), start = text.indexOf("(");
  let depth = 0, end = start;
  for (; end < text.length; end++) {
    if ("([{".includes(text[end])) depth++;
    if (")]}".includes(text[end]) && --depth === 0) break;
  }
  const list = [""]; depth = 0;
  for (const c of text.slice(start + 1, end)) {
    if ("([{".includes(c)) depth++;
    if (")]}".includes(c)) depth--;
    if (c === "," && !depth) list.push(""); else list[list.length - 1] += c;
  }
  return list.map(p => p.split("=")[0].trim()).filter(Boolean);
}
function* combinations(options, chosen = []) {
  if (chosen.length === options.length) { yield chosen; return; }
  for (const value of options[chosen.length]) yield* combinations(options, [...chosen, value]);
}

const proved = {}, open = [];
for (const [target, name, label] of methods) {
  const names = parameters(target[name]);
  let match;
  search: for (const sample of samples) {
    const parts = sample.path.split("/").slice(3).map(decodeURIComponent);
    const b = sample.body ?? {}, fields = Object.keys(b);
    const options = names.map(p => {
      const key = snake(p), values = [undefined, ...parts];
      if (fields.length) values.unshift(b);
      const rest = Object.fromEntries(Object.entries(b).filter(([k]) => !names.map(snake).includes(k)));
      if (Object.keys(rest).length && Object.keys(rest).length < fields.length) values.unshift(rest);
      for (const f of fields)
        if (f === key || f === p || f.startsWith(key) || key.startsWith(f) || f.endsWith("_" + key)) values.unshift(b[f]);
      if (b.content_b64 !== undefined) values.unshift(bytes(b.content_b64));
      if (key in sample.query) values.unshift(number(sample.query[key]), sample.query[key]);
      if (Object.keys(sample.query).length) values.push(
        Object.fromEntries(Object.entries(sample.query).map(([k, v]) => [k, number(v)])));
      return values.slice(0, 9);
    });
    // One cheap call decides whether this method can reach the route at all.
    const probe = await emitted(target, name, names.map((_, i) => parts[Math.min(i + 1, parts.length - 1)] ?? "x"));
    if (probe && probe.method !== sample.method) continue;
    let tries = 0;
    for (const args of combinations(options)) {
      if (++tries > 4000) break;
      if (same(await emitted(target, name, args), sample)) { match = sample; break search; }
    }
  }
  if (match) proved[label] = match.route; else open.push(label);
}
const total = new Set(samples.map(s => s.route));
console.log(JSON.stringify({methods: methods.length, proved: Object.keys(proved).length, open,
  routes_with_samples: total.size, routes_proved: new Set(Object.values(proved)).size, proved_by: proved}, null, 1));
