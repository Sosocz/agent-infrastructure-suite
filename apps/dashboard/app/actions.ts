"use server";

import { revalidatePath } from "next/cache";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";

import { ORG_COOKIE, SESSION_COOKIE, call, me, message } from "@/lib/api.ts";

// Server actions: Next.js checks the Origin header of every action (CSRF protection). Secrets returned
// by the API (session, one-time tokens, new API keys) are never logged and never put in a URL.

const VERIFY_COOKIE = "ais_verify";

function options(maxAge: number) {
  return {
    httpOnly: true,
    sameSite: "lax" as const,
    secure: process.env.AIS_PORTAL_INSECURE_COOKIES !== "1",
    path: "/",
    maxAge,
  };
}

function text(form: FormData, name: string) {
  const value = form.get(name);
  return typeof value === "string" ? value : "";
}

// values: what the user typed, echoed back on error so React's automatic form reset does not erase it.
export type FormState = { error?: string; secret?: string; info?: string; values?: Record<string, string>; checkout?: string } | undefined;

export async function testPurchase(_: FormState, form: FormData): Promise<FormState> {
  const org = await currentOrg();
  const result = await call<{ id: string; state: string }>("POST", `orgs/${org}/billing/checkouts`, {
    body: { request_id: text(form, "request_id"), kind: text(form, "kind"), selection: text(form, "selection") },
  });
  if (!result.ok) return { error: result.message };
  revalidatePath("/app/billing");
  return { checkout: result.data.id, info: "Local test checkout created. Select a simulated outcome." };
}

export async function settleTestPurchase(_: FormState, form: FormData): Promise<FormState> {
  const org = await currentOrg();
  const result = await call<{ state: string }>("POST", `orgs/${org}/billing/checkouts/${encodeURIComponent(text(form, "checkout"))}/simulate`, {
    body: { outcome: text(form, "outcome") },
  });
  if (!result.ok) return { error: result.message };
  revalidatePath("/app/billing");
  revalidatePath("/app");
  return { info: "Simulated checkout " + result.data.state + "." };
}

export async function accountPassword(_: FormState, form: FormData): Promise<FormState> {
  const next = text(form, "new_password");
  if (next !== text(form, "confirmation")) return { error: "The new passwords do not match." };
  const result = await call("POST", "account/password", { body: {
    current_password: text(form, "current_password"), new_password: next,
  } });
  if (!result.ok) return { error: result.message };
  return { info: "Password changed. Your other sessions have been revoked." };
}

export async function switchPlan(_: FormState, form: FormData): Promise<FormState> {
  if (form.get("confirm") !== "on") return { error: "Confirm the plan change first." };
  const org = await currentOrg();
  const result = await call("POST", `orgs/${org}/subscription`, { body: { plan: text(form, "plan") } });
  if (!result.ok) return { error: result.message };
  revalidatePath("/app", "layout");
  return { info: "Plan updated. Existing usage and credit history are retained." };
}

async function start(token: string, org?: string) {
  const jar = await cookies();
  jar.set(SESSION_COOKIE, token, options(7 * 24 * 3600));
  const profile = await me();
  const first = org ?? (profile.ok ? profile.data.organizations[0]?.id : undefined);
  if (first) jar.set(ORG_COOKIE, first, options(7 * 24 * 3600));
}

export async function signup(_: FormState, form: FormData): Promise<FormState> {
  const result = await call<{
    session_token: string;
    organization: { id: string };
    email_verification: { delivery: string; token?: string };
  }>("POST", "account/signup", {
    mode: "public",
    body: { email: text(form, "email"), password: text(form, "password"), organization: text(form, "organization") },
  });
  if (!result.ok) return { error: result.status === 422 ? "Check the fields: the password needs 12 characters or more." : result.message };
  await start(result.data.session_token, result.data.organization.id);
  const token = result.data.email_verification.token;
  if (token) (await cookies()).set(VERIFY_COOKIE, token, options(48 * 3600));
  redirect("/app");
}

export async function login(_: FormState, form: FormData): Promise<FormState> {
  const result = await call<{ session_token: string }>("POST", "account/login", {
    mode: "public",
    body: { email: text(form, "email"), password: text(form, "password") },
  });
  if (!result.ok) return { error: result.status === 422 ? message("invalid_credentials") : result.message };
  await start(result.data.session_token);
  redirect("/app");
}

export async function logout() {
  await call("POST", "account/logout");
  const jar = await cookies();
  for (const name of [SESSION_COOKIE, ORG_COOKIE, VERIFY_COOKIE]) jar.delete(name);
  redirect("/");
}

export async function switchOrganization(form: FormData) {
  const org = text(form, "org");
  const profile = await me();
  if (profile.ok && profile.data.organizations.some((o) => o.id === org)) {
    (await cookies()).set(ORG_COOKIE, org, options(7 * 24 * 3600));
  }
  redirect("/app");
}

export async function verifyEmail(_: FormState, form: FormData): Promise<FormState> {
  const jar = await cookies();
  const token = text(form, "token") || jar.get(VERIFY_COOKIE)?.value || "";
  const result = await call("POST", "account/verify-email", { mode: "public", body: { token } });
  if (!result.ok) return { error: result.message };
  jar.delete(VERIFY_COOKIE);
  revalidatePath("/app");
  return { info: "Email verified. You can now create API keys." };
}

export async function createOrganization(_: FormState, form: FormData): Promise<FormState> {
  const result = await call<{ id: string }>("POST", "orgs", { body: { name: text(form, "name") } });
  if (!result.ok) return { error: result.message };
  (await cookies()).set(ORG_COOKIE, result.data.id, options(7 * 24 * 3600));
  redirect("/app");
}

async function currentOrg() {
  const org = (await cookies()).get(ORG_COOKIE)?.value;
  // Only a well-formed organization id may reach a mutating path; the API still checks membership.
  if (!org || !/^org_[0-9a-f]{1,64}$/.test(org)) redirect("/app");
  return org;
}

export async function createKey(_: FormState, form: FormData): Promise<FormState> {
  const org = await currentOrg();
  const modules = form.getAll("modules").filter((m): m is string => typeof m === "string");
  const result = await call<{ key: string }>("POST", `orgs/${org}/api-keys`, {
    body: { name: text(form, "name"), role: text(form, "role"), modules },
  });
  if (!result.ok) return { error: result.status === 422 && !modules.length ? "Select at least one product." : result.message };
  revalidatePath("/app/keys");
  return { secret: result.data.key };
}

export async function revokeKey(_: FormState, form: FormData): Promise<FormState> {
  if (form.get("confirm") !== "on") return { error: "Tick the box to confirm: a revoked key cannot be restored." };
  const org = await currentOrg();
  const result = await call("DELETE", `orgs/${org}/api-keys/${encodeURIComponent(text(form, "id"))}`);
  if (!result.ok) return { error: result.message };
  revalidatePath("/app/keys");
  return { info: "API key revoked." };
}

export async function invite(_: FormState, form: FormData): Promise<FormState> {
  const org = await currentOrg();
  const result = await call<{ invitation: { delivery: string; token?: string } }>("POST", `orgs/${org}/invitations`, {
    body: { email: text(form, "email"), role: text(form, "role") },
  });
  if (!result.ok) return { error: result.message };
  revalidatePath("/app/members");
  const token = result.data.invitation.token;
  return token
    ? { secret: token, info: "Development mode: share this invitation code with the invitee." }
    : result.data.invitation.delivery === "queued"
      ? { info: "Invitation created and queued for email delivery." }
      : { info: "Invitation created. An operator delivers it while email sending is not configured." };
}

export async function acceptInvitation(_: FormState, form: FormData): Promise<FormState> {
  const result = await call<{ organization: string }>("POST", "account/invitations/accept", {
    body: { token: text(form, "token") },
  });
  if (!result.ok) return { error: result.message };
  (await cookies()).set(ORG_COOKIE, result.data.organization, options(7 * 24 * 3600));
  redirect("/app");
}

export async function changeRole(form: FormData) {
  const org = await currentOrg();
  const result = await call("PATCH", `orgs/${org}/members/${encodeURIComponent(text(form, "user"))}`, {
    body: { role: text(form, "role") },
  });
  redirect(result.ok ? "/app/members" : "/app/members?failed=1");
}

export async function pendingVerification() {
  return Boolean((await cookies()).get(VERIFY_COOKIE)?.value);
}

// ---- Manager actions run with the member session (D-07). Agent and observer events never go through the
// console: proofs must come from an independent process holding its own API key.

const ID = /^[A-Za-z0-9._:-]{1,128}$/;

function lines(value: string) {
  return value.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
}

export async function createMission(_: FormState, form: FormData): Promise<FormState> {
  const state = await buildMission(form);
  if (!state?.error) return state;
  const values: Record<string, string> = {};
  for (const [k, v] of form.entries()) if (typeof v === "string" && !k.startsWith("$")) values[k] = v;
  return { ...state, values };
}

async function buildMission(form: FormData): Promise<FormState> {
  const items: Record<string, number> = Object.create(null);
  for (const line of lines(text(form, "items"))) {
    const [name, weight = "1", ...extra] = line.split(/[;,\t]/).map((p) => p.trim());
    if (extra.length || !ID.test(name) || !/^[1-9][0-9]{0,6}$/.test(weight) || Number(weight) > 1_000_000) return { error: `Invalid item line: ${line.slice(0, 80)}` };
    if (name in items) return { error: `Duplicate item: ${name}` };
    items[name] = Number(weight);
  }
  if (!Object.keys(items).length) return { error: "List at least one item." };
  const critical = lines(text(form, "critical"));
  const unknown = critical.find((c) => !(c in items));
  if (unknown) return { error: `Critical item not in the list: ${unknown}` };

  const contract: Record<string, unknown> = { minimum_coverage: text(form, "minimum_coverage") || "1" };
  const cost = text(form, "max_cost");
  if (cost) {
    if (!/^\d{1,9}(\.\d{1,6})?$/.test(cost)) return { error: "Budget: an amount in EUR, up to 6 decimals." };
    const [whole, frac = ""] = cost.split(".");
    contract.maximum_cost_micros = Number(whole) * 1_000_000 + Number(frac.padEnd(6, "0"));
  }
  const hours = text(form, "deadline_hours");
  if (hours) {
    if (!/^[1-9][0-9]{0,3}$/.test(hours) || Number(hours) > 8760) return { error: "Deadline: whole hours, at most 8760." };
    contract.deadline_seconds = Number(hours) * 3600;
  }
  if (form.get("human_review") === "on") contract.human_review = true;
  const mode = text(form, "mode");
  if (mode !== "exhaustive" && mode !== "statistical") return { error: "Select a certification mode." };
  if (mode === "statistical") {
    if (form.get("consent") !== "on") return { error: "Statistical certification needs the explicit risk acknowledgement." };
    const risk_limit = text(form, "risk_limit").trim();
    if (!risk_limit) return { error: "Specify the accepted risk limit." };
    contract.certification = { mode, risk_limit };
  }

  const job = await call<{ id: string }>("POST", "contracts/missions", {
    mode: "manage",
    body: { job: { name: text(form, "name") || "Mission", items, critical }, contract },
  });
  if (!job.ok) return { error: job.message };
  revalidatePath("/app/missions");
  redirect(`/app/missions/${encodeURIComponent(job.data.id)}`);
}

async function missionAction(form: FormData, path: (id: string) => string) {
  const id = text(form, "id");
  if (!ID.test(id)) redirect("/app/missions");
  const result = await call("POST", path(encodeURIComponent(id)), { mode: "manage" });
  revalidatePath(`/app/missions/${encodeURIComponent(id)}`);
  redirect(`/app/missions/${encodeURIComponent(id)}${result.ok ? "" : `?error=${encodeURIComponent(result.code)}`}`);
}

export async function closeMission(form: FormData) {
  if (form.get("confirm") !== "on") redirect(`/app/missions/${encodeURIComponent(text(form, "id"))}?error=confirm_required`);
  await missionAction(form, (id) => `jobs/${id}/close`);
}

export async function startAudit(form: FormData) {
  await missionAction(form, (id) => `contracts/${id}/audit/start`);
}

export async function recordFailure(_: FormState, form: FormData): Promise<FormState> {
  const body = Object.fromEntries(["task", "environment", "model", "method", "cause"].map((k) => [k, text(form, k)]));
  const result = await call("POST", "failures", { mode: "manage", body });
  if (!result.ok) return { error: result.message };
  revalidatePath("/app/failures");
  return { info: "Failure recorded." };
}

const MAX_UPLOAD = 4 * 1024 * 1024;

export async function registerDataset(_: FormState, form: FormData): Promise<FormState> {
  const file = form.get("file");
  if (!(file instanceof File) || file.size === 0) return { error: "Choose a file." };
  if (file.size > MAX_UPLOAD) return { error: "Files above 4 MB: use the API or SDK (streamed fingerprint)." };
  const content_b64 = Buffer.from(await file.arrayBuffer()).toString("base64");
  const result = await call<{ id: string }>("POST", "datasets/register", {
    mode: "manage",
    body: { content_b64, source: text(form, "source"), license: text(form, "license"), personal_data: form.get("personal_data") === "on" },
  });
  if (!result.ok) return { error: result.status === 422 ? "Check the source and use an SPDX licence identifier (e.g. MIT, CC-BY-4.0)." : result.message };
  revalidatePath("/app/datasets");
  redirect(`/app/datasets/${encodeURIComponent(result.data.id)}`);
}

export async function createKnowledge(_: FormState, form: FormData): Promise<FormState> {
  const hours = text(form, "ttl_hours");
  if (!/^[1-9][0-9]{0,5}$/.test(hours)) return { error: "Time to live: whole hours." };
  const result = await call<{ id: string }>("POST", "knowledge", {
    mode: "manage",
    body: { source: text(form, "source"), version: text(form, "version"), ttl_seconds: Number(hours) * 3600 },
  });
  if (!result.ok) return { error: result.message };
  revalidatePath("/app/knowledge");
  redirect(`/app/knowledge/${encodeURIComponent(result.data.id)}`);
}

// Transfer: the task ID of an artifact is its file name without the last extension.
const TASK = /^[a-zA-Z0-9._:/-]{1,128}$/;
function taskOf(file: File) {
  const name = file.name.replace(/\.[^./]*$/, "") || file.name;
  return TASK.test(name) ? name : null;
}
async function digestFile(file: File) {
  const { createHash } = await import("node:crypto");
  return createHash("sha256").update(Buffer.from(await file.arrayBuffer())).digest("hex");
}
function artifacts(form: FormData) {
  const files = form.getAll("artifacts").filter((f): f is File => f instanceof File && f.size > 0);
  const total = files.reduce((n, f) => n + f.size, 0);
  return { files, total };
}

/** Parses "task: parent other" lines into the dependency map the API expects. */
export async function parseTasks(raw: string): Promise<Record<string, string[]> | string> {
  const out: Record<string, string[]> = {};
  for (const line of raw.split(/\r?\n/).map((l) => l.trim()).filter(Boolean)) {
    const [task, rest = ""] = line.split(":", 2).map((p) => p.trim());
    const parents = rest.split(/[\s,]+/).filter(Boolean);
    if (!task || !TASK.test(task) || parents.some((p) => !TASK.test(p))) return `Line not understood: "${line.slice(0, 60)}".`;
    if (out[task]) return `Task "${task}" is listed twice.`;
    out[task] = parents;
  }
  return Object.keys(out).length ? out : "List at least one task.";
}

export async function exportTransfer(_: FormState, form: FormData): Promise<FormState> {
  const dependencies = await parseTasks(text(form, "tasks"));
  if (typeof dependencies === "string") return { error: dependencies };
  const { files, total } = artifacts(form);
  if (total > MAX_UPLOAD) return { error: "Artifacts above 4 MB in all: use the API or SDK." };
  const done: Record<string, string> = {};
  for (const file of files) {
    const task = taskOf(file);
    if (!task || !(task in dependencies)) return { error: `"${file.name}" does not name a listed task (file name without extension = task ID).` };
    if (done[task]) return { error: `Two files name the task "${task}".` };
    done[task] = await digestFile(file);
  }
  const result = await call<{ id: string }>("POST", "transfers/export", {
    mode: "manage",
    body: { goal: text(form, "goal"), dependencies, completed: Object.keys(done), artifacts: done },
  });
  if (!result.ok) return { error: result.code === "invalid_dependencies" ? "The tasks do not form a valid plan: check every parent is listed and completed tasks only depend on completed tasks." : result.message };
  revalidatePath("/app/transfers");
  redirect(`/app/transfers/${encodeURIComponent(result.data.id)}`);
}

export type TransferCheck = FormState & { reusable?: string[]; mismatch?: string; missing?: string[] };

/** The receiving side: sends the bytes it actually holds; the API recomputes each digest. */
export async function checkTransfer(_: TransferCheck, form: FormData): Promise<TransferCheck> {
  const id = text(form, "id");
  if (!ID.test(id)) return { error: "Unknown transfer." };
  const stored = await call<{ manifest: { goal: string; dependencies: Record<string, string[]>; completed: string[]; artifacts: Record<string, string> }; plan: { required_results: string[] } }>(
    "GET", `transfers/${encodeURIComponent(id)}`, { mode: "console" });
  if (!stored.ok) return { error: stored.message };
  const { files, total } = artifacts(form);
  if (total > MAX_UPLOAD) return { error: "Artifacts above 4 MB in all: use the API or SDK." };
  const required = stored.data.plan.required_results;
  const content: Record<string, string> = {};
  for (const file of files) {
    const task = taskOf(file);
    if (task && required.includes(task)) content[task] = Buffer.from(await file.arrayBuffer()).toString("base64");
  }
  const missing = required.filter((t) => !(t in content));
  if (missing.length) return { missing, error: `Give the artifact of: ${missing.join(", ")}.` };
  const m = stored.data.manifest;
  const result = await call<{ reusable: string[] }>("POST", "transfers/import", {
    mode: "manage",
    body: { goal: m.goal, dependencies: m.dependencies, completed: m.completed, artifacts: m.artifacts, content_b64: content },
  });
  if (!result.ok) return result.code === "artifact_mismatch"
    ? { mismatch: "At least one file differs from what the sender recorded: nothing is reusable. Ask the sender for the exact artifacts." }
    : { error: result.message };
  revalidatePath("/app/transfers");
  return { reusable: result.data.reusable, info: "Every required artifact matches the sender's digest." };
}
