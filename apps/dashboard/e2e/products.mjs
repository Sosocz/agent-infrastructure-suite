/**
 * Browser journeys of Transfer, Audit and Sync on a running local portal, as a signed-in member, with real
 * files and real keys. Prepare the account and keys with e2e/products_setup.py, then:
 *
 *   CHROME=<chrome> SETUP=<setup.json> BASE=http://127.0.0.1:3767 node e2e/products.mjs <empty folder>
 */
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { readFileSync } from "node:fs";
import { join } from "node:path";

const { CHROME, SETUP, PORT = "9335", BASE = "http://127.0.0.1:3100" } = process.env;
const [folder] = process.argv.slice(2);
assert.ok(CHROME && SETUP && folder, "Set CHROME and SETUP and give an empty folder.");
assert.ok(["127.0.0.1", "localhost"].includes(new URL(BASE).hostname), "Local portal only.");
const setup = JSON.parse(readFileSync(SETUP, "utf8"));
const file = (name) => join(setup.files, name);
const chrome = spawn(CHROME, [`--remote-debugging-port=${PORT}`, `--user-data-dir=${folder}/profile-${PORT}`, "--headless", "about:blank"], { stdio: "ignore" });
const pause = (ms) => new Promise((r) => setTimeout(r, ms));
let target;
for (let i = 0; i < 40 && !target; i++) { await pause(250); target = await fetch(`http://127.0.0.1:${PORT}/json`).then((r) => r.json()).then((l) => l.find((x) => x.type === "page")).catch(() => null); }
assert.ok(target, "Chrome did not start.");
const socket = new WebSocket(target.webSocketDebuggerUrl); await new Promise((r) => { socket.onopen = r; });
let last = 0; const waiting = new Map(), errors = [];
socket.onmessage = (m) => {
  const d = JSON.parse(m.data);
  if (d.id) { waiting.get(d.id)(d.result ?? d.error ?? {}); waiting.delete(d.id); }
  else if (d.method === "Runtime.exceptionThrown") errors.push(d.params.exceptionDetails.text);
  else if (d.method === "Log.entryAdded" && d.params.entry.level === "error" && !/status of 404/.test(d.params.entry.text)) errors.push(d.params.entry.text.slice(0, 200));
};
const cdp = (method, params = {}) => new Promise((r) => { waiting.set(++last, r); socket.send(JSON.stringify({ id: last, method, params })); });
const js = async (expression) => (await cdp("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true })).result?.value;
const until = async (expression, tries = 200) => { for (let i = 0; i < tries; i++) { if (await js(expression)) return true; await pause(150); } return false; };
const open = async (path) => { await cdp("Page.navigate", { url: BASE + path }); await until(`document.readyState==="complete"`); await pause(400); };
for (const d of ["Runtime", "Page", "Log", "DOM"]) await cdp(d + ".enable");

let failed = 0;
const check = async (name, ok) => {
  console.log(`${ok ? "passed" : "FAILED"} ${name}`);
  if (!ok) { failed++; console.log("  page says:", (await js(`[...document.querySelectorAll("[role=alert],[role=status]")].map(e => e.textContent).join(" | ")`))?.slice(-500)); }
};
// Types into a React field the way a keyboard does.
const type = (selector, value) => js(`(() => { const el = document.querySelector(${JSON.stringify(selector)});
  const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : el instanceof HTMLSelectElement ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, "value").set.call(el, ${JSON.stringify(value)});
  el.dispatchEvent(new Event("input", { bubbles: true })); el.dispatchEvent(new Event("change", { bubbles: true })); return true; })()`);
const tick = (selector, on = true) => js(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); if (el.checked !== ${on}) el.click(); return true; })()`);
const attach = async (selector, paths) => {
  const { result } = await cdp("Runtime.evaluate", { expression: `document.querySelector(${JSON.stringify(selector)})` });
  await cdp("DOM.setFileInputFiles", { objectId: result.objectId, files: paths });
};
const click = (selector) => js(`(() => { document.querySelector(${JSON.stringify(selector)}).click(); return true; })()`);
const textOf = (selector) => js(`document.querySelector(${JSON.stringify(selector)})?.textContent ?? ""`);

// Sign in as the member.
await open("/login");
await type('input[name="email"]', setup.email);
await type('input[name="password"]', setup.password);
await click('form button');
await check("signed in", await until(`location.pathname.startsWith("/app")`));

// Transfer: export with real artifacts, then check what a receiver holds.
await open("/app/transfers");
await js(`document.querySelector("details.panel").open = true`);
await type('input[name="goal"]', "Publish the quarterly report");
await type('textarea[name="tasks"]', "extract:\nclean: extract\nreport: clean");
await attach('input[name="artifacts"]', [file("extract.json")]);
await click('details.panel form button');
await check("transfer exported, detail opened", await until(`location.pathname.startsWith("/app/transfers/") && document.body.textContent.includes("Resume this mission")`));
await check("the plan says clean is ready and extract is needed", /Ready to start: clean.*needs: extract/s.test(await textOf("main")));
const transfer = await js("location.pathname");
await attach('form input[name="artifacts"]', [join(setup.files, "altered", "extract.json")]);
await click('form input[name="id"] ~ button');
await check("a modified artifact is refused", await until(`document.body.textContent.includes("differs from what the sender recorded")`));
await open(transfer);
await attach('form input[name="artifacts"]', [file("extract.json")]);
await click('form input[name="id"] ~ button');
await check("the exact artifact is reusable", await until(`document.querySelector('[role=status]')?.textContent.includes("Reusable without redoing: extract")`));

// Audit: the manager commits and draws, the observer checks its copies.
await open("/app/audit");
await type('input[name="manager"]', setup.manager);
await type('input[name="observer_id"]', setup.observer_id);
await attach('input[name="files"]', setup.population.map(file));
await type('input[name="critical"]', "contract.txt");
await tick('input[name="solo"]'); await tick('input[name="consent"]');
await click('form:has(input[name="observer_id"]) button');
await check("audit committed and sample drawn", await until(`document.body.textContent.includes("Check in this order")`));
if (!(await js(`document.body.textContent.includes("Check in this order")`))) { console.log("page says:", await textOf("[role=alert]")); process.exit(1); }
const order = (await textOf('[role=status]')).split("Check in this order:")[1].trim().split(" → ");
await check("the critical file comes first", order[0] === "contract.txt");
// First run without the second drawn file: the audit must stay open.
await type('form:has(input[name="plan"]) input[name="observer"]', setup.observer);
await type('form:has(input[name="plan"]) input[name="manager"]', setup.manager);
await attach('form:has(input[name="plan"]) input[name="files"]', [file(order[0])]);
await click('form:has(input[name="plan"]) button');
await check("a missing drawn file keeps the audit open", await until(`document.body.textContent.includes("The audit stays open: give ${order[1]}")`));
await attach('form:has(input[name="plan"]) input[name="files"]', setup.population.map(file));
await click('form:has(input[name="plan"]) button');
await check("the decision and a signed certificate come back", await until(`document.body.textContent.includes("Decision:") && document.body.textContent.includes("signature valid")`));
await check("the decision is accept", (await textOf("main")).includes("Decision: accept"));

// Sync: manager creates the workspace and a task; agent A claims and submits; agent B reviews.
await open("/app/sync");
await type('input[type="password"]', setup.sync_manager);
await js(`document.querySelector("details.panel").open = true`);
await type('input[name="members"]', `${setup.agent_a_id} ${setup.agent_b_id} ${setup.reviewer_id}`);
await click('details.panel form button');
await check("workspace created and opened", await until(`document.body.textContent.includes("Tasks") && document.body.textContent.includes("No task yet")`));
await js(`[...document.querySelectorAll("details")].find(d => d.textContent.includes("Add a task")).open = true`);
await type('input[name="task"]', "report");
await attach('input[name="input"]', [file("extract.json")]);
await click('form:has(input[name="input"]) button');
await check("task added", await until(`[...document.querySelectorAll("td")].some(td => td.textContent === "ready")`));
const work = (op) => click(`button[value="${op}"]`);
const workForm = async (epoch) => {
  await js(`[...document.querySelectorAll("details")].find(d => d.textContent.includes("Work on a task")).open = true`);
  const form = 'form:has(button[value="claim_task"])';
  await type(`${form} input[name="task"]`, "report");
  await type(`${form} input[name="revision"]`, "1");
  if (epoch) await type(`${form} input[name="epoch"]`, String(epoch));
};
await type('input[type="password"]', setup.agent_a); await workForm();
await work("claim_task");
await check("agent A claims the task with epoch 1", await until(`document.querySelector('[role=status]')?.textContent.includes('"epoch":1')`));
await type('input[type="password"]', setup.agent_b); await workForm();
await work("claim_task");
await check("agent B cannot claim a task under lease", await until(`!!document.querySelector('[role=alert]')`));
await type('input[type="password"]', setup.agent_a); await workForm(1);
await attach('form:has(button[value="claim_task"]) input[name="result"]', [file("result.txt")]);
await work("submit_result");
await check("agent A submits its result", await until(`[...document.querySelectorAll("td")].some(td => td.textContent === "submitted")`));
await work("request_review");
await check("agent A asks for review", await until(`[...document.querySelectorAll("td")].some(td => td.textContent === "in_review")`));
await type('input[type="password"]', setup.reviewer); await workForm(1);
await attach('form:has(button[value="claim_task"]) input[name="result"]', [file("result.txt")]);
await work("review");
await check("the reviewer approves the same result", await until(`[...document.querySelectorAll("td")].some(td => td.textContent === "reviewed")`));
await type('textarea[name="text"]', "Report reviewed, ready to publish.");
await click('form:has(textarea[name="text"]) button');
await type('input[type="password"]', setup.agent_a); await js(`[...document.querySelectorAll("button")].find(b => b.textContent === "Open").click()`);
await check("agent A receives the message", await until(`document.body.textContent.includes("Report reviewed, ready to publish.")`));
await type('input[name="resources"]', "docs/report.md");
await click('form:has(input[name="resources"]) button');
await check("agent A reserves a path", await until(`[...document.querySelectorAll("td")].some(td => td.textContent === "docs/report.md")`));
// Presence, then a reservation held by someone else: neither may break the page nor the release of one's own paths.
await click('form:has(select[name="status"]) button');
await check("agent A states its presence", await until(`[...document.querySelectorAll("td")].some(td => td.textContent === "active" && td.previousElementSibling?.textContent === "active")`));
const reopen = async (key) => { await type('input[type="password"]', key); await js(`[...document.querySelectorAll("button")].find(b => b.textContent === "Open").click()`); await pause(1500); };
await reopen(setup.agent_b);
await type('input[name="resources"]', "docs/other.md");
await click('form:has(input[name="resources"]) button');
await check("agent B reserves another path", await until(`[...document.querySelectorAll("td")].some(td => td.textContent === "docs/other.md")`));
await reopen(setup.agent_a);
await js(`[...document.querySelectorAll("button")].find(b => b.textContent === "Release the paths I hold").click()`);
await check("agent A releases its own path only", await until(`(() => { const t = [...document.querySelectorAll("td")].map(td => td.textContent); return !t.includes("docs/report.md") && t.includes("docs/other.md"); })()`));

// Names: the manager names agent A, who is then found by that name from an agent's key.
await type('input[type="password"]', setup.sync_manager); await js(`[...document.querySelectorAll("button")].find(b => b.textContent === "Open").click()`);
await pause(1500);
await js(`[...document.querySelectorAll("details")].find(d => d.textContent.includes("Name the agents")).open = true`);
await type('textarea[name="agent_names"]', "constructor " + setup.agent_a_id + "\nwrong line here");
await click('form:has(textarea[name="agent_names"]) button');
await check("a wrong line is named and the text is kept", await until(`document.querySelector("[role=alert]")?.textContent.includes('check "wrong line here"') && document.querySelector('textarea[name="agent_names"]').value.startsWith("constructor ")`));
await type('textarea[name="agent_names"]', "builder " + setup.agent_a_id);
await click('form:has(textarea[name="agent_names"]) button');
await check("the manager names agent A", await until(`[...document.querySelectorAll("td")].some(td => td.textContent === "builder")`));
await type('input[type="password"]', setup.agent_b);
await js(`[...document.querySelectorAll("details")].find(d => d.textContent.includes("Find an agent by name")).open = true`);
await type('input[name="name"]', "builder");
await click('form:has(input[name="name"]) button');
await check("agent B finds it by name", await until(`[...document.querySelectorAll("details")].find(d => d.textContent.includes("Find an agent by name")).textContent.includes(${JSON.stringify(setup.agent_a_id.slice(0, 8))})`));
await check("no key is stored by the browser", !(await js(`[${JSON.stringify(setup.manager)}, ${JSON.stringify(setup.agent_a)}].some(k =>
  document.cookie.includes(k) || Object.values(localStorage).some(v => v.includes(k)) || Object.values(sessionStorage).some(v => v.includes(k)))`)));
await check("no script error", errors.length === 0);
if (errors.length) console.log(errors.join("\n"));
socket.close(); chrome.kill();
process.exit(failed ? 1 : 0);
