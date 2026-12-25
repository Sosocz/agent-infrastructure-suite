"use server";

import { createHash, randomUUID } from "node:crypto";

import { explain, machine, validKey } from "@/lib/machine.ts";

const NAME = /^[A-Za-z0-9_-]{1,96}$/, KEYID = /^[a-f0-9]{32}$/;
const str = (form: FormData, name: string) => (typeof form.get(name) === "string" ? (form.get(name) as string).trim() : "");
const int = (form: FormData, name: string) => Number.parseInt(str(form, name), 10);
const words = (raw: string) => raw.split(/[\s,]+/).filter(Boolean);
async function digest(form: FormData, name: string) {
  const file = form.get(name);
  if (!(file instanceof File) || file.size === 0) return null;
  if (file.size > 4 * 1024 * 1024) return "too_big";
  return createHash("sha256").update(Buffer.from(await file.arrayBuffer())).digest("hex");
}

export type Step = { error?: string; done?: string; data?: unknown; workspace?: string };

/** One Sync operation with the member's own key. The list of operations is closed. */
export async function syncStep(_: Step, form: FormData): Promise<Step> {
  const key = str(form, "key"), op = str(form, "op"), workspace = str(form, "workspace");
  if (!validKey(key)) return { error: "Give your API key (product sync) at the top of the page." };
  const body: Record<string, unknown> = { op, request_id: "portal-" + randomUUID() };
  if (op !== "create_workspace") {
    if (!KEYID.test(workspace)) return { error: "Open a workspace first (its 32-character ID)." };
    body.workspace = workspace;
  }
  const task = str(form, "task"), revision = int(form, "revision"), epoch = int(form, "epoch");
  const fenced = () => { body.task = task; body.revision = revision; body.epoch = epoch; return NAME.test(task) && revision > 0 && epoch > 0; };
  switch (op) {
    case "create_workspace": {
      const members = words(str(form, "members"));
      if (!members.length || !members.every((m) => KEYID.test(m))) return { error: "List the member key IDs (32 hexadecimal characters each)." };
      body.members = members; break;
    }
    case "add_task": {
      const input = await digest(form, "input");
      if (!NAME.test(task) || !input || input === "too_big") return { error: "Give a task name (letters, digits, _ -) and its input file (4 MB at most)." };
      Object.assign(body, { task, input_sha256: input, dependencies: words(str(form, "dependencies")) }); break;
    }
    case "claim_task":
      if (!NAME.test(task) || !(revision > 0)) return { error: "Give the task name and its revision (1 for a new task)." };
      Object.assign(body, { task, revision, lease_seconds: 600 }); break;
    case "heartbeat": case "request_review": case "release_task":
      if (!fenced()) return { error: "Give the task, its revision and the epoch your claim returned." };
      if (op === "heartbeat") body.lease_seconds = 600;
      break;
    case "submit_result": case "review": {
      if (!fenced()) return { error: "Give the task, its revision and the epoch of the claim." };
      const result = await digest(form, "result");
      if (!result || result === "too_big") return { error: "Give the result file (4 MB at most): only its digest is sent." };
      body.result_sha256 = result;
      if (op === "review") {
        const verdict = str(form, "verdict");
        if (verdict !== "approve" && verdict !== "reject") return { error: "Choose approve or reject." };
        body.verdict = verdict;
      }
      break;
    }
    case "send_message": {
      const text = str(form, "text"), to = str(form, "to");
      if (!text) return { error: "Write the message." };
      if (to && !KEYID.test(to)) return { error: "The recipient is a member key ID, or leave it empty for everyone." };
      Object.assign(body, { text: text.slice(0, 2048), kind: "note", ...(to ? { to } : {}) }); break;
    }
    case "ack": {
      const seq = int(form, "seq");
      if (!(seq >= 0)) return { error: "Unknown message." };
      body.seq = seq; break;
    }
    case "reserve": {
      const resources = words(str(form, "resources"));
      if (!resources.length) return { error: "List the paths to reserve." };
      Object.assign(body, { resources, lease_seconds: 600, ...(str(form, "purpose") ? { purpose: str(form, "purpose").slice(0, 280) } : {}) }); break;
    }
    case "release": {
      let epochs: Record<string, number>;
      try { epochs = JSON.parse(str(form, "epochs")); } catch { return { error: "Release with the epochs your reservation returned." }; }
      Object.assign(body, { resources: Object.keys(epochs).sort(), epochs }); break;
    }
    case "presence": {
      const status = str(form, "status");
      if (!["active", "busy", "limited", "offline"].includes(status)) return { error: "Choose a presence." };
      body.status = status; break;
    }
    case "set_agent_names": {
      const names = new Map<string, string>(), revision = int(form, "directory_revision");
      for (const line of str(form, "agent_names").split("\n").map((l) => l.trim()).filter(Boolean)) {
        const [name = "", member = "", ...rest] = line.split(/[\s:=]+/).filter(Boolean);
        if (!NAME.test(name) || !KEYID.test(member) || rest.length || names.has(name)) return { error: `One name and one member key ID per line, each name once: check "${line.slice(0, 80)}".` };
        names.set(name, member);
      }
      if (names.size > 256) return { error: "A workspace has at most 256 names." };
      if (!(revision > 0)) return { error: "Open the workspace first." };
      Object.assign(body, { agent_names: Object.fromEntries(names), directory_revision: revision }); break;
    }
    default:
      return { error: "Unknown operation." };
  }
  const answer = await machine(key, "POST", "sync", body);
  if (!answer.ok) return { error: op === "set_agent_names" && answer.code === "stale_version"
    ? "The names changed since you opened this workspace: open it again, then make your change." : explain(answer.code, answer.status) };
  const created = op === "create_workspace" ? String((answer.data as { workspace?: string }).workspace ?? "") : undefined;
  return { done: op, data: answer.data, workspace: created };
}

export type Found = { error?: string; name?: string; truncated?: boolean; agents?: { workspace: string; member: string }[] };

/** Live agents with one name, in every workspace the key belongs to. */
export async function findAgent(_: Found, form: FormData): Promise<Found> {
  const key = str(form, "key"), name = str(form, "name");
  if (!validKey(key)) return { error: "Give your API key (product sync) at the top of the page." };
  if (!NAME.test(name)) return { error: "An agent name has letters, digits, _ and - only." };
  const answer = await machine<Found>(key, "GET", "sync/directory/agents/" + name);
  return answer.ok ? { name, truncated: answer.data.truncated, agents: answer.data.agents } : { error: explain(answer.code, answer.status) };
}

export type View = { error?: string; workspace?: string; members?: unknown; tasks?: unknown; reservations?: unknown; inbox?: unknown };

/** What the key's holder sees of one workspace. */
export async function syncView(key: string, workspace: string): Promise<View> {
  if (!validKey(key)) return { error: "Give your API key (product sync)." };
  if (!KEYID.test(workspace)) return { error: "A workspace ID has 32 hexadecimal characters." };
  const [members, tasks, reservations, inbox] = await Promise.all(
    ["members", "tasks", "reservations", "inbox"].map((part) => machine(key, "GET", `sync/${workspace}/${part}`)),
  );
  const failed = [members, tasks, reservations, inbox].find((a) => !a!.ok);
  if (failed && !failed.ok) return { error: explain(failed.code, failed.status) };
  const data = (a: typeof members) => (a!.ok ? a!.data : null);
  return { workspace, members: data(members), tasks: data(tasks), reservations: data(reservations), inbox: data(inbox) };
}
