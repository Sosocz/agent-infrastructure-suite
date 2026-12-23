/**
 * Browser checks of the public pages and the lab, on a running portal. No package: Chrome is driven directly.
 *
 *   CHROME=<chrome or chrome-headless-shell> node e2e/lab.mjs <empty folder for screenshots> [path ...]
 *   options by environment: BASE (http://127.0.0.1:3100), PORT (9333), JOURNEYS=1 to use the lab as a visitor would
 *
 * Own checks, narrower than axe: overflow, contrast, unnamed controls, one h1, duplicate ids, console and policy errors.
 */
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { writeFileSync } from "node:fs";

const { CHROME, PORT = "9333", BASE = "http://127.0.0.1:3100", JOURNEYS } = process.env;
const [shots, ...wanted] = process.argv.slice(2);
assert.ok(CHROME && shots, "Set CHROME and give a folder for the screenshots.");
assert.ok(["127.0.0.1", "localhost"].includes(new URL(BASE).hostname), "Local portal only.");
const chrome = spawn(CHROME, [`--remote-debugging-port=${PORT}`, `--user-data-dir=${shots}/profile-${PORT}`, "--hide-scrollbars", "--headless", "about:blank"], { stdio: "ignore" });
const pause = ms => new Promise(r => setTimeout(r, ms));
let target;
for (let i = 0; i < 40 && !target; i++) { await pause(250); target = await fetch(`http://127.0.0.1:${PORT}/json`).then(r => r.json()).then(l => l.find(x => x.type === "page")).catch(() => null); }
assert.ok(target, "Chrome did not start.");
const socket = new WebSocket(target.webSocketDebuggerUrl); await new Promise(r => { socket.onopen = r; });
let last = 0; const waiting = new Map(), errors = [];
socket.onmessage = m => {
  const d = JSON.parse(m.data);
  if (d.id) { waiting.get(d.id)(d.result ?? {}); waiting.delete(d.id); }
  else if (d.method === "Runtime.exceptionThrown") errors.push(d.params.exceptionDetails.exception?.description?.slice(0, 200) ?? d.params.exceptionDetails.text);
  else if (d.method === "Runtime.consoleAPICalled" && d.params.type === "error") errors.push("console " + d.params.args.map(a => a.value ?? a.description).join(" ").slice(0, 200));
  else if (d.method === "Log.entryAdded" && d.params.entry.level === "error") errors.push(`${d.params.entry.source} ${d.params.entry.text}`.replace(/data:[^']{40,}/, "data:…").slice(0, 300));
};
const cdp = (method, params = {}) => new Promise(r => { waiting.set(++last, r); socket.send(JSON.stringify({ id: last, method, params })); });
const js = async expression => (await cdp("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true })).result?.value;
const until = async (expression, tries = 60) => { for (let i = 0; i < tries; i++) { if (await js(expression)) return true; await pause(150); } return false; };
const size = width => cdp("Emulation.setDeviceMetricsOverride", { width, height: 900, deviceScaleFactor: 1, mobile: false });
const open = async path => { await cdp("Page.navigate", { url: `${BASE}/${path}` }); await until(`document.readyState==="complete"&&location.pathname===${JSON.stringify("/" + path.split("?")[0])}`); };
for (const d of ["Runtime", "Page", "Log"]) await cdp(d + ".enable");

const CHECK = `(() => { const out = [];
  if (document.documentElement.scrollWidth > innerWidth) out.push("overflow " + document.documentElement.scrollWidth);
  const lum = c => { const f = v => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4 }; return .2126 * f(c[0]) + .7152 * f(c[1]) + .0722 * f(c[2]) };
  const ink = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
  const rgb = s => { ink.clearRect(0, 0, 1, 1); ink.fillStyle = s; ink.fillRect(0, 0, 1, 1); return [...ink.getImageData(0, 0, 1, 1).data] };
  const seen = new Set();
  for (const e of document.querySelectorAll("main *")) {
    if (![...e.childNodes].some(c => c.nodeType === 3 && c.data.trim()) || !e.getClientRects().length || e.closest("svg,title,option,[aria-busy=true]")) continue;
    let b = e, back; while (b) { const c = rgb(getComputedStyle(b).backgroundColor); if (c[3] > 250) { back = c; break } b = b.parentElement } back ??= [255, 255, 255];
    const s = getComputedStyle(e), a = lum(rgb(s.color)), z = lum(back), r = (Math.max(a, z) + .05) / (Math.min(a, z) + .05), large = parseFloat(s.fontSize) >= 24;
    const k = e.tagName + "." + e.className + " " + r.toFixed(2); if (r < (large ? 3 : 4.5) && !seen.has(k)) { seen.add(k); out.push("contrast " + k) } }
  for (const e of document.querySelectorAll("main input,main select,main textarea,main button,main a")) if (e.type !== "hidden" && !(e.textContent.trim() || e.labels?.[0]?.textContent.trim() || e.getAttribute("aria-label"))) out.push("unnamed " + e.outerHTML.slice(0, 90));
  const ids = [...document.querySelectorAll("[id]")].map(e => e.id); if (new Set(ids).size < ids.length) out.push("duplicate id");
  if (document.querySelectorAll("h1").length !== 1) out.push("h1 count");
  for (const e of document.querySelectorAll('i[class^=s],u[class^=s]')) if (/^s\\d/.test(e.className) && rgb(getComputedStyle(e).backgroundColor)[3] === 0) { out.push("series without colour " + e.className); break }
  const wrong = document.querySelector(".outputs [role=alert]"); if (wrong) out.push("run error " + wrong.textContent);
  return out })()`;

let bad = 0;
for (const path of wanted) {
  await size(1440); await open(path);
  await until(`!document.querySelector(".outputs[aria-busy]") || !!document.querySelector(".outputs[aria-busy=false] details,.outputs .alert,.outputs .offline")`);
  const found = new Set();
  for (const theme of ["light", "dark"]) for (const width of [390, 768, 1024, 1440]) {
    await size(width); await js(`document.documentElement.dataset.theme="${theme}"; new Promise(r => setTimeout(r, 60))`);
    for (const f of await js(CHECK) ?? ["no answer"]) found.add(f);
    if (width === 390 && theme === "light" || width === 1440 && theme === "dark") {
      const { data } = await cdp("Page.captureScreenshot", { format: "jpeg", quality: 60, captureBeyondViewport: true });
      writeFileSync(`${shots}/${path.replaceAll("/", "_") || "home"}_${width}.jpg`, Buffer.from(data, "base64"));
    }
  }
  for (const e of errors.splice(0)) found.add(e);
  bad += found.size; console.log("/" + path, found.size ? "\n  " + [...found].join("\n  ") : "ok");
}

if (JOURNEYS) {
  const step = async (name, ok) => { if (!await ok) { bad++; console.log("FAILED", name); } else console.log("passed", name); };
  const key = async (name, code) => { for (const type of ["keyDown", "keyUp"]) await cdp("Input.dispatchKeyEvent", { type, key: name, code: name, windowsVirtualKeyCode: code, ...(name === "Enter" && type === "keyDown" ? { text: "\r" } : {}) }); };
  const ready = `!!document.querySelector(".outputs[aria-busy=false] details")`;
  await size(1440); await open("lab/sentinel");
  await step("an engine answers on opening", until(ready));
  const before = await js(`document.querySelector(".outputs dl").textContent`);
  await js(`document.querySelector(".inputs input[type=range]").focus()`);
  for (let i = 0; i < 25; i++) await key("ArrowRight", 39);
  await step("a slider moved with the keyboard changes the answer", until(`document.querySelector(".outputs[aria-busy=false] dl")?.textContent !== ${JSON.stringify(before)}`));
  await js(`(() => { const t = document.querySelector(".inputs textarea"), set = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set; set.call(t, "[1, 0,"); t.dispatchEvent(new Event("input", { bubbles: true })) })()`);
  await step("invalid JSON is announced, the page stays usable", until(`!!document.querySelector(".bad-json") && document.querySelector("textarea").getAttribute("aria-invalid") === "true"`));
  await js(`(() => { const t = document.querySelector(".inputs textarea"), set = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set; set.call(t, "[7]"); t.dispatchEvent(new Event("input", { bubbles: true })) })()`);
  await step("a value refused by the engine gives a clear message", until(`!!document.querySelector(".outputs [role=alert]")`));
  await open("lab/compare?a=referee&b=credit");
  await step("two chosen experiments are compared", js(`document.querySelectorAll(".compare > section").length === 2 && [...document.querySelectorAll(".compare-form select")].map(s => s.value).join() === "referee,credit"`));
  await open("lab"); await key("Tab", 9);
  await step("the first Tab reaches the skip link", js(`document.activeElement.className === "skip"`));
  await key("Enter", 13);
  await step("the skip link leads to the content", until(`location.hash === "#main"`));
  await open("lab/failures");
  await step("failures are listed with their numbers", js(`document.querySelectorAll(".failed p").length > 10 && !document.querySelector("main").textContent.includes("{0}")`));
  await open("lab/reproduce");
  const file = await js(`document.querySelector("td a[href^='/lab/data/']").href`);
  await step("a result file opens as JSON", js(`fetch(${JSON.stringify(file)}).then(r => r.ok && r.json()).then(Boolean)`));
  await cdp("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "reduce" }] });
  await open("lab");
  await step("no motion when the visitor asks for none", js(`[...document.querySelectorAll("*")].every(e => e.getAnimations().every(a => a.playState !== "running" || (a.effect.getComputedTiming().duration ?? 0) < 20))`));
  errors.splice(0).forEach(e => { bad++; console.log("error", e); });
}
console.log("problems", bad); await cdp("Browser.close"); process.exit(bad ? 1 : 0);
