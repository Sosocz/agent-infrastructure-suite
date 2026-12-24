"use server";

import { createHash, randomUUID } from "node:crypto";

import { explain, machine, validKey } from "@/lib/machine.ts";

const ITEM = /^[a-zA-Z0-9._:/-]{1,128}$/;
const MAX = 4 * 1024 * 1024;
const sha = (b: Buffer) => createHash("sha256").update(b).digest("hex");
const field = (form: FormData, name: string) => (typeof form.get(name) === "string" ? (form.get(name) as string).trim() : "");

async function files(form: FormData) {
  const list = form.getAll("files").filter((f): f is File => f instanceof File && f.size > 0);
  if (list.reduce((n, f) => n + f.size, 0) > MAX) return "Files above 4 MB in all: use the API or SDK.";
  const out: Record<string, Buffer> = {};
  for (const f of list) {
    if (!ITEM.test(f.name)) return `"${f.name}": a file name may use letters, digits and . _ : / - only.`;
    if (out[f.name]) return `"${f.name}" is given twice.`;
    out[f.name] = Buffer.from(await f.arrayBuffer());
  }
  return out;
}

export type Prepared = {
  error?: string;
  job?: string; scope?: Record<string, unknown>; order?: string[]; critical?: string[];
  population?: number; riskLimit?: string; separation?: string;
};

/** Manager: commit the digests of the whole population, then draw the sample once. */
export async function prepareAudit(_: Prepared, form: FormData): Promise<Prepared> {
  const key = field(form, "manager"), observer = field(form, "observer_id");
  if (!validKey(key)) return { error: "Give a manager API key that starts with ais_." };
  if (!/^[0-9a-f]{32}$/.test(observer)) return { error: "Give the observer key's ID (32 hexadecimal characters, on the API keys page)." };
  if (form.get("consent") !== "on") return { error: explain("consent_required") };
  const population = await files(form);
  if (typeof population === "string") return { error: population };
  const names = Object.keys(population);
  if (names.length < 2) return { error: "Give at least two files: the population to audit." };
  const critical = field(form, "critical").split(/[\s,]+/).filter(Boolean);
  const unknown = critical.filter((c) => !names.includes(c));
  if (unknown.length) return { error: `Critical items must be files of the population: ${unknown.join(", ")}.` };
  if (critical.length >= names.length) return { error: "Leave at least one item outside the critical list: it is the sampled part." };
  const artifacts = Object.fromEntries(names.map((n) => [n, sha(population[n]!)]));
  const riskLimit = field(form, "risk_limit") || "0.05";
  // The revision names this exact population: auditing the same files again under the same criterion is a
  // second draw on one campaign, which the API refuses so that a sample cannot be redrawn until it passes.
  const revision = "pop-" + sha(Buffer.from(JSON.stringify(Object.entries(artifacts).sort()))).slice(0, 24);
  const spec = {
    request_id: "portal-" + randomUUID(), observer, critical, consent: true,
    minimum_coverage: field(form, "minimum_coverage") || "0.9", risk_limit: riskLimit,
    ...(form.get("solo") === "on" ? { solo: true } : {}),
    campaign: {
      criterion_sha256: sha(Buffer.from(field(form, "criterion") || "file is correct")), revision,
      artifacts, family: revision, budget: riskLimit,
    },
  };
  const prepared = await machine<{ id: string; scope: Record<string, unknown> }>(key, "POST", "audit/prepare", spec);
  if (!prepared.ok) return { error: explain(prepared.code, prepared.status) };
  const drawn = await machine<{ next_items: string[]; population: number }>(key, "POST", `audit/${prepared.data.id}/start`, {});
  if (!drawn.ok) return { error: explain(drawn.code, drawn.status) };
  return {
    job: prepared.data.id, scope: prepared.data.scope, critical, order: drawn.data.next_items,
    population: drawn.data.population, riskLimit, separation: String(prepared.data.scope.separation ?? ""),
  };
}

export type Checked = {
  error?: string; stoppedAt?: string; checked?: { item: string; verdict: string }[];
  decision?: string; violations?: string[]; state?: string; guarantee?: unknown; certificate?: string; signature?: string;
};

/** Observer: check its own copies in the drawn order, until the sequential test can stop; then the decision. */
export async function observeAudit(_: Checked, form: FormData): Promise<Checked> {
  const observer = field(form, "observer"), manager = field(form, "manager");
  if (!validKey(observer) || !validKey(manager)) return { error: "Give the observer key, and the manager key for the decision." };
  if (observer === manager) return { error: "The observer and the manager must be two different keys." };
  let plan: { job: string; scope: Record<string, unknown>; order: string[]; critical: string[] };
  try { plan = JSON.parse(field(form, "plan")); } catch { return { error: "Prepare the audit first." }; }
  if (!/^[0-9a-f]{32}$/.test(plan.job)) return { error: "Prepare the audit first." };
  const copies = await files(form);
  if (typeof copies === "string") return { error: copies };
  const failing = new Set(form.getAll("failing").map(String));
  const checked: Checked["checked"] = [];
  let stoppedAt: string | undefined, state = "continue";
  for (const [n, item] of [...plan.critical, ...plan.order].entries()) {
    const bytes = copies[item];
    if (!bytes) { stoppedAt = item; break; }
    const verdict = failing.has(item) ? "failed" : "success";
    const seen = await machine(observer, "POST", "audit/observe", {
      job_id: plan.job, scope: plan.scope, event_id: `portal-${n}`,
      data: { items: [{ item, status: verdict, sha256: sha(bytes) }] },
    });
    if (!seen.ok) return { checked, error: `${item}: ${explain(seen.code, seen.status)}` };
    checked.push({ item, verdict });
    if (n >= plan.critical.length) {
      const status = await machine<{ audit?: { state?: string } }>(manager, "GET", `audit/${plan.job}/status`);
      if (!status.ok) return { checked, error: explain(status.code, status.status) };
      state = status.data.audit?.state ?? state;
      if (state !== "continue") break;
    }
  }
  // A missing copy keeps the audit open: the drawn order cannot skip an item. Run again with that file.
  if (stoppedAt) return { checked, stoppedAt, state };
  const final = await machine<{ decision: string; violations: string[]; certification?: { state?: string; guarantee?: unknown } }>(
    manager, "POST", `audit/${plan.job}/finalize`, {});
  if (!final.ok) return { checked, error: explain(final.code, final.status) };
  const signed = await machine(manager, "POST", `audit/${plan.job}/certificate`, {});
  if (!signed.ok) return { checked, error: explain(signed.code, signed.status) };
  const verified = await machine<{ signature_valid?: boolean; current_validity?: string }>(manager, "POST", `audit/${plan.job}/check`, signed.data);
  return {
    checked, stoppedAt, decision: final.data.decision, violations: final.data.violations,
    state: final.data.certification?.state, guarantee: final.data.certification?.guarantee,
    certificate: JSON.stringify(signed.data, null, 2),
    signature: verified.ok ? `signature ${verified.data.signature_valid ? "valid" : "invalid"} · ${verified.data.current_validity}` : explain(verified.code, verified.status),
  };
}
