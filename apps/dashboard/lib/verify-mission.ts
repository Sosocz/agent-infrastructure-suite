/** One fixed Verify mission, run with the operator's two demonstration keys. Visitors choose nothing. */
import { createHash } from "node:crypto";

export const VERIFY_PATH = "verify/prepare";
export type Step = { label: string; call: string; outcome: string; state: "wait" | "ok" | "info" };
export type MissionResult = { error?: string; steps?: Step[]; certificate?: string; elapsedMs?: number };
type Json = Record<string, any>;

const digest = (data: string) => createHash("sha256").update(data).digest("hex");
const FILES = { "report.pdf": "%PDF-1.7 quarterly report", "data.csv": "id,amount\n1,10\n2,20\n" };
type Item = keyof typeof FILES;

/** solo: the same member made both keys; the API accepts that only when it is declared (decision D-14). */
export function missionSpec(observer: string, requestId: string, solo = false) {
  return {
    request_id: requestId, revision: "release-1", observer, ...(solo ? { solo: true } : {}),
    criterion_sha256: digest("both files present and byte-identical"),
    artifacts: Object.fromEntries(Object.entries(FILES).map(([name, data]) => [name, digest(data)])),
    critical: ["data.csv"],
  };
}

export async function executeMission(base: string, manager: string, observer: string, observerId: string,
  requestId: string, send: typeof fetch = fetch, solo = false): Promise<MissionResult> {
  const start = performance.now();
  async function call(key: string, path: string, body?: unknown): Promise<Json> {
    const response = await send(new URL("/v1/verify/" + path, base), {
      method: body === undefined ? "GET" : "POST", headers: { "X-API-Key": key, "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: "no-store", redirect: "error", signal: AbortSignal.timeout(15_000),
    });
    if (!response.ok) {
      let detail = "";
      try { const body = await response.json() as { detail?: unknown }; if (typeof body.detail === "string" && /^[a-z0-9_]{1,64}$/.test(body.detail)) detail = ` (${body.detail})`; } catch { /* keep the status only */ }
      throw new Error(`The API answered HTTP ${response.status}${detail}.`);
    }
    return await response.json() as Json;
  }
  try {
    const job = await call(manager, "prepare", missionSpec(observerId, requestId, solo));
    const prove = (item: Item, event_id: string) => call(observer, "observe", {
      job_id: job.id, scope: job.scope, event_id, data: { items: [{ item, status: "success", sha256: digest(FILES[item]) }] },
    });
    await prove("report.pdf", "check-1");
    const first = await call(manager, `${job.id}/status`);
    await prove("data.csv", "check-2");
    const final = await call(manager, `${job.id}/finalize`, {});
    const receipt = await call(manager, `${job.id}/certificate`, {});
    const checked = await call(manager, `${job.id}/check`, receipt);
    const open = Array.isArray(first.unresolved) ? first.unresolved.join(", ") : String(first.unresolved ?? "");
    return {
      elapsedMs: Math.round(performance.now() - start), certificate: JSON.stringify(receipt, null, 2),
      steps: [
        { label: "Criteria committed", call: "POST /v1/verify/prepare", outcome: "report.pdf + data.csv", state: "info" },
        { label: "First proof, then status", call: "GET /v1/verify/{id}/status", outcome: `${first.decision} · missing ${open}`, state: "wait" },
        { label: "Second proof, then decision", call: "POST /v1/verify/{id}/finalize", outcome: String(final.decision), state: final.decision === "accept" ? "ok" : "wait" },
        { label: "Certificate checked", call: "POST /v1/verify/{id}/check",
          outcome: `signature ${checked.signature_valid ? "valid" : "invalid"} · ${checked.current_validity}`,
          state: checked.signature_valid && checked.current_validity === "current" ? "ok" : "wait" },
      ],
    };
  } catch (error) {
    return { error: error instanceof Error && error.message.startsWith("The API answered") ? error.message : "The API did not answer." };
  }
}
