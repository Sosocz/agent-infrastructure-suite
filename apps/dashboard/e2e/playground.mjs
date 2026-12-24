/**
 * Browser journey of the playground's Verify mission on a running local portal, with real test keys.
 *
 *   CHROME=<chrome> KEYS=<json file {manager, observer, observer_id}> node e2e/playground.mjs <empty folder>
 *   options: BASE (http://127.0.0.1:3100), PORT (9334)
 *
 * The keys file holds verify keys of one test member: the run without "solo" must be refused by the API
 * (decision D-14), the run with it must be accepted and end with a valid signed certificate.
 */
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { readFileSync } from "node:fs";

const { CHROME, KEYS, PORT = "9334", BASE = "http://127.0.0.1:3100" } = process.env;
const [folder] = process.argv.slice(2);
assert.ok(CHROME && KEYS && folder, "Set CHROME and KEYS and give an empty folder.");
assert.ok(["127.0.0.1", "localhost"].includes(new URL(BASE).hostname), "Local portal only.");
const keys = JSON.parse(readFileSync(KEYS, "utf8"));
const chrome = spawn(CHROME, [`--remote-debugging-port=${PORT}`, `--user-data-dir=${folder}/profile-${PORT}`, "--headless", "about:blank"], { stdio: "ignore" });
const pause = ms => new Promise(r => setTimeout(r, ms));
let target;
for (let i = 0; i < 40 && !target; i++) { await pause(250); target = await fetch(`http://127.0.0.1:${PORT}/json`).then(r => r.json()).then(l => l.find(x => x.type === "page")).catch(() => null); }
assert.ok(target, "Chrome did not start.");
const socket = new WebSocket(target.webSocketDebuggerUrl); await new Promise(r => { socket.onopen = r; });
let last = 0; const waiting = new Map(), errors = [];
socket.onmessage = m => {
  const d = JSON.parse(m.data);
  if (d.id) { waiting.get(d.id)(d.result ?? {}); waiting.delete(d.id); }
  else if (d.method === "Runtime.exceptionThrown") errors.push(d.params.exceptionDetails.text);
  else if (d.method === "Log.entryAdded" && d.params.entry.level === "error") errors.push(d.params.entry.text.slice(0, 200));
};
const cdp = (method, params = {}) => new Promise(r => { waiting.set(++last, r); socket.send(JSON.stringify({ id: last, method, params })); });
const js = async expression => (await cdp("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true })).result?.value;
const until = async (expression, tries = 200) => { for (let i = 0; i < tries; i++) { if (await js(expression)) return true; await pause(150); } return false; };
for (const d of ["Runtime", "Page", "Log"]) await cdp(d + ".enable");

let failed = 0;
const check = (name, ok) => { console.log(`${ok ? "passed" : "FAILED"} ${name}`); if (!ok) failed++; };
// Fill a React-controlled form the way typing does, then submit it.
const run = async solo => {
  await cdp("Page.navigate", { url: `${BASE}/playground` });
  await until(`document.readyState==="complete" && !!document.querySelector('input[name="observer_id"]')`);
  await pause(500);
  const values = JSON.stringify({ manager: keys.manager, observer: keys.observer, observer_id: keys.observer_id });
  return js(`(async () => {
    const form = document.querySelector('input[name="observer_id"]').form, v = ${values};
    const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set;
    for (const [k, x] of Object.entries(v)) { const el = form.elements[k]; set.call(el, x); el.dispatchEvent(new Event("input", { bubbles: true })); }
    form.elements.consent.checked = true;
    form.elements.solo.checked = ${solo};
    form.querySelector("button").click();
    return true;
  })()`);
};
const panel = `[...document.querySelectorAll("section.result")].pop()`;

await run(false);
check("without solo, the API's refusal is shown",
  await until(`(${panel}).querySelector('[role=alert]')?.textContent.includes("invalid_or_shared_observer")`));
await run(true);
check("with solo, every step is listed", await until(`(${panel}).querySelectorAll("ol li").length === 4`));
const text = await js(`(${panel}).textContent`);
check("the decision is accept", /Second proof, then decision.*accept/s.test(text));
check("the certificate is signed and current", /signature valid · current/.test(text));
check("the signed certificate is shown", await js(`!!(${panel}).querySelector("details pre")?.textContent.includes("{")`));
check("no key appears in the page", !(await js(`document.body.innerHTML.includes(${JSON.stringify(keys.manager)}) || document.body.innerHTML.includes(${JSON.stringify(keys.observer)})`)));
check("no script error", errors.length === 0);
if (errors.length) console.log(errors.join("\n"));
socket.close(); chrome.kill();
process.exit(failed ? 1 : 0);
