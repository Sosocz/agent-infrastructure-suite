import "server-only";

/**
 * Calls the AIS API with a machine key typed by the member. Sync, Verify and Audit refuse console sessions
 * (an agent or an observer must act with its own key), so these pages forward the key for one request and
 * never store it. Only paths of the named product are allowed.
 */
export type Answer<T = Record<string, unknown>> = { ok: true; data: T } | { ok: false; status: number; code: string };

const KEY = /^ais_[A-Za-z0-9_-]{8,128}$/;

export function validKey(key: string) {
  return KEY.test(key);
}

export async function machine<T = Record<string, unknown>>(
  key: string, method: "GET" | "POST", path: string, body?: unknown,
): Promise<Answer<T>> {
  const base = process.env.AIS_API_URL;
  if (!base) return { ok: false, status: 0, code: "config" };
  if (!KEY.test(key) || !/^(audit|sync)(\/[A-Za-z0-9._:-]+)*(\?[A-Za-z0-9=&_-]*)?$/.test(path)) return { ok: false, status: 0, code: "invalid_request" };
  let response: Response;
  try {
    response = await fetch(new URL("/v1/" + path, base), {
      method, cache: "no-store", redirect: "manual", signal: AbortSignal.timeout(15_000),
      headers: { "X-API-Key": key, Accept: "application/json", ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    return { ok: false, status: 0, code: "unreachable" };
  }
  let payload: unknown = null;
  try { payload = await response.json(); } catch { /* keep the status */ }
  if (response.ok) return { ok: true, data: payload as T };
  const detail = (payload as { detail?: unknown } | null)?.detail;
  return { ok: false, status: response.status, code: typeof detail === "string" && /^[a-z0-9_]{1,64}$/.test(detail) ? detail : "http_" + response.status };
}

const WORDS: Record<string, string> = {
  invalid_api_key: "This API key is not valid or was revoked.",
  module_forbidden: "This key does not include the product. Create a key with it.",
  role_forbidden: "This key's role cannot do this step.",
  invalid_or_shared_observer: "The observer key must be an observer key of this product, created by another member, or declare solo.",
  observer_not_assigned: "This is not the observer named when the audit was prepared.",
  audit_artifact_mismatch: "This file differs from the bytes committed when the audit was prepared.",
  draw_required: "Start the audit (draw the sample) first.",
  audit_started: "The sample of this audit was already drawn.",
  risk_budget_exhausted: "These files were already audited under this criterion and its whole risk budget is spent: a new draw would not keep the stated risk.",
  audit_family_conflict: "These files were already audited under this criterion: a second draw would spend the risk budget again. Change the files or the criterion.",
  consent_required: "Statistical assurance needs explicit consent.",
  invalid_statistical_policy: "Check the minimum coverage and the risk limit (decimals such as 0.9 and 0.05).",
  stale_version: "The task changed since (new epoch or revision): another agent claimed it. Open the workspace again.",
  lease_lost: "Your claim is no longer current (lease expired or another agent claimed the task): claim again.",
  not_available: "This task is not available to claim: another agent holds it, or it is already done.",
  named_agent_not_member: "Only a member of the workspace can be given a name.",
  dependency_pending: "A task this one depends on is not finished yet.",
  review_mismatch: "Review the same result file the author submitted, after the author asked for review.",
  self_review: "The author of a result cannot review it.",
  reserved: "Another agent holds one of these paths.",
  unreachable: "The API cannot be reached.",
  config: "AIS_API_URL is not set on the portal server.",
  invalid_request: "Check the key and the identifiers.",
};

export function explain(code: string, status = 0) {
  return WORDS[code] ?? `The API refused this step (${status ? status + ", " : ""}${code}).`;
}
