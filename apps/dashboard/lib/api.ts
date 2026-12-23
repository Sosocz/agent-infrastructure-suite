import "server-only";

import { cookies, headers as incoming } from "next/headers";

// Server-side client for /v1. Session tokens live in an httpOnly cookie and never reach the browser's
// JavaScript. Product pages read through the console mode (session + organization, read-only).

export const SESSION_COOKIE = "ais_session";
export const ORG_COOKIE = "ais_org";

export type Costs = {
  billed_micros: number;
  estimated_micros: number;
  failed_micros: number;
  total_micros: number;
  by_category: Record<string, number>;
  by_model: Record<string, number>;
  attempts: number;
  charges: number;
  settled: boolean;
};

export type SampleAudit = {
  mode: "statistical";
  method: string;
  risk_limit: string;
  prior: [number, number];
  population: number;
  tolerance: number;
  audit_started: boolean;
  state: "not_started" | "continue" | "certified" | "proved" | "refuted";
  guarantee: "statistical" | "exact" | null;
  checked: number;
  defects: number;
  seed_digest?: string;
};

export type ContractCheck = {
  job_id: string;
  valid: boolean;
  violations: string[];
  rules: Record<string, unknown>;
  decision?: "accept" | "reject" | "unknown";
  threshold_state?: "pass" | "fail" | "unknown";
  certification?: SampleAudit;
};

export type Fraction = { num: string; den: string };

/** Mission receipt from GET /v1/jobs: blocks depend on the modules granted. */
export type Job = {
  id: string;
  name: string;
  created_at: string;
  closed_at: string | null;
  status: string;
  expected?: number;
  validated?: number;
  claimed?: number;
  errors?: number;
  skipped?: number;
  duplicates?: number;
  ratio?: number;
  weighted_ratio?: number;
  done_weight?: number;
  total_weight?: number;
  formats?: string[];
  overclaimed?: number;
  critical_missing_count?: number;
  contradictions?: number;
  conflict_count?: number;
  costs?: Costs;
  contract?: ContractCheck;
};

export type Discrepancies = {
  overclaimed_items: string[];
  critical_missing: string[];
  failed_items: string[];
};

export type CostReport = Costs & {
  currency: string;
  limit_micros: number | null;
  over_budget: boolean;
  micros_per_validated_item?: Fraction | null;
};

export type Page = {
  items: { id: string; created_at: string; version: number; summary: Record<string, unknown> }[];
  limit: number;
  offset: number;
  has_more: boolean;
};

export type Organization = { id: string; name: string | null; plan: string; role: string };
export type Me = {
  user: { id: string; email: string; email_verified: boolean };
  organizations: Organization[];
};
export type PlanSpec = {
  label: string;
  modules: string[];
  requests_per_month: number | null;
  hard_limit: boolean;
  max_api_keys: number;
  self_service: boolean;
  monthly_price_micros: number | null;
  price_per_1000_requests_micros: number | null;
};
export type Usage = {
  period: string;
  plan: string;
  requests: number;
  by_product: Record<string, number>;
  quota: number | null;
  remaining: number | null;
};
export type Preview = Usage & {
  product_lines: { product: string; quantity: number; unit_requests: number | null; price_micros: number | null; amount_micros: number | null }[];
  currency: string;
  lines: { item: string; plan?: string; quantity?: number; amount_micros: number | null }[];
  total_micros: number | null;
  status: "preview" | "prices_not_configured";
};
export type ApiKey = {
  id: string;
  name: string | null;
  role: string;
  modules: string[];
  created_at: string;
  created_by: string | null;
  revoked: boolean;
  revoked_at: string | null;
};
export type Member = { user_id: string; email: string; role: string; created_at: string };

export type Result<T> =
  | { ok: true; data: T }
  | { ok: false; status: number; code: string; message: string };

const MESSAGES: Record<string, string> = {
  config: "AIS_API_URL is not set on the portal server.",
  unreachable: "The API cannot be reached.",
  invalid_session: "Your session has expired. Sign in again.",
  invalid_session_or_organization: "Your session has expired or you left this organization.",
  invalid_credentials: "Wrong email or password.",
  too_many_attempts: "Too many attempts. Wait 15 minutes and try again.",
  email_taken: "An account already uses this email.",
  invalid_email: "This email address is not valid.",
  email_not_verified: "Verify your email address before creating API keys.",
  module_forbidden: "This product is not included in your plan.",
  module_not_in_plan: "This product is not included in your plan.",
  role_forbidden: "Your role does not allow this action.",
  org_role_forbidden: "Your role in this organization does not allow this action.",
  owner_required: "Only an owner can do this.",
  last_owner: "An organization needs at least one owner.",
  api_key_limit: "API key limit of your plan reached. Revoke a key or change plan.",
  payment_setup_required: "Paid plans are activated by our team after an agreement.",
  invalid_or_expired_token: "This link is invalid, expired or already used.",
  invitation_for_another_verified_email: "This invitation is for another verified email address.",
  not_found: "Not found.",
  contract_not_found: "No contract is defined for this mission.",
  not_statistical_contract: "This mission uses exhaustive certification.",
  historical_detail_unavailable: "Detailed discrepancies are not available for this older mission.",
  quota_exceeded: "Monthly request quota reached.",
  insufficient_credits: "Insufficient platform credits for this operation.",
  test_payments_disabled: "Local payment testing is disabled on this API.",
  test_prices_not_configured: "The operator has not configured the local test catalogue.",
  checkout_request_conflict: "This checkout request ID already belongs to a different purchase.",
  checkout_outcome_conflict: "This checkout already has a different final outcome.",
  audit_label_fixed: "This item already has a different verdict; audit labels cannot change.",
  confirm_required: "Tick the confirmation box first.",
  rate_limited: "Too many requests per second. Try again in a moment.",
  console_read_only: "Your role allows reading only, or your email is not verified yet.",
  mission_started: "Events were already recorded: the contract can no longer be set.",
  audit_started: "The sample audit has already started.",
  job_open: "Close the mission first.",
  statistical_mode_requires_population: "Statistical certification needs non-critical items to sample.",
  statistical_mode_requires_unit_weights: "Statistical certification needs every non-critical item to weigh 1.",
  statistical_mode_requires_tolerance: "Statistical certification needs a minimum coverage below 100%.",
  insufficient_grants_for_closure: "Closing needs Coverage, Contract and Economics in your plan.",
};

export function message(code: string, status = 0) {
  return MESSAGES[code] ?? (status ? `API error (${status}).` : "Unexpected error.");
}

function fail(status: number, code: string): Result<never> {
  return { ok: false, status, code, message: message(code, status) };
}

export async function session() {
  const jar = await cookies();
  return { token: jar.get(SESSION_COOKIE)?.value, org: jar.get(ORG_COOKIE)?.value };
}

// console: member session reads; manage: member session running a manager action (D-07, POST only).
type Mode = "public" | "account" | "console" | "manage";

export async function call<T>(
  method: "GET" | "POST" | "PATCH" | "DELETE",
  path: string,
  { body, mode = "account", token }: { body?: unknown; mode?: Mode; token?: string } = {},
): Promise<Result<T>> {
  const base = process.env.AIS_API_URL;
  if (!base) return fail(0, "config");
  const headers: Record<string, string> = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  // Pass the browser's address to the API so pre-authentication limits are per client, not per portal.
  // Only the last hop is kept (the one the reverse proxy wrote); the API trusts it only from
  // FORWARDED_ALLOW_IPS, so a forged value from an untrusted peer is ignored there.
  const client = ((await incoming()).get("x-forwarded-for") ?? "").split(",").pop()?.trim() ?? "";
  if (/^[0-9A-Fa-f:.]{2,45}$/.test(client)) headers["X-Forwarded-For"] = client;
  if (mode !== "public") {
    const current = await session();
    const bearer = token ?? current.token;
    if (!bearer) return fail(401, "invalid_session");
    headers.Authorization = "Bearer " + bearer;
    if (mode === "console" || mode === "manage") {
      if (!current.org || !/^org_[0-9a-f]{1,64}$/.test(current.org)) return fail(401, "invalid_session_or_organization");
      headers["X-AIS-Organization"] = current.org;
      if (mode === "manage") headers["X-AIS-Console-Action"] = "manager";
    }
  }
  let response: Response;
  try {
    response = await fetch(new URL("/v1/" + path, base), {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: "no-store",
      redirect: "manual",
      signal: AbortSignal.timeout(15_000),
    });
  } catch {
    return fail(0, "unreachable");
  }
  if (response.ok) return { ok: true, data: (await response.json()) as T };
  let code = "http_" + response.status;
  try {
    const payload = (await response.json()) as { detail?: unknown };
    if (typeof payload.detail === "string" && /^[a-z_]{1,64}$/.test(payload.detail)) code = payload.detail;
  } catch {
    // non-JSON body: keep the HTTP code
  }
  return fail(response.status, code);
}

const get = <T>(path: string) => call<T>("GET", path, { mode: "console" });
const seg = encodeURIComponent;

export const PAGE_SIZE = 50;
export const PRODUCTS = ["failures", "datasets", "transfers", "experiments", "knowledge"] as const;
export type Product = (typeof PRODUCTS)[number];

export const me = () => call<Me>("GET", "account/me");
export const plans = () => call<Record<string, PlanSpec>>("GET", "plans", { mode: "public" });
export const organization = (org: string) =>
  call<Organization & { created_at: string; limits: PlanSpec }>("GET", `orgs/${seg(org)}`);
export const usage = (org: string, period?: string) => call<Usage>("GET", `orgs/${seg(org)}/usage` + (period ? "?period=" + seg(period) : ""));
export const preview = (org: string, period?: string) => call<Preview>("GET", `orgs/${seg(org)}/billing/preview` + (period ? "?period=" + seg(period) : ""));
export type CreditWallet = { balance: number; granted: number; consumed: number; enabled: boolean; costs: Record<string, number> | null; unit: string };
export type TestCatalog = { mode: "local_test"; currency: "EUR"; credits: Record<string, { credits: number; amount_micros: number }>; subscriptions: Record<string, { credits: number; amount_micros: number }> };
export const wallet = (org: string) => call<CreditWallet>("GET", `orgs/${seg(org)}/credits`);
export const testCatalog = (org: string) => call<TestCatalog>("GET", `orgs/${seg(org)}/billing/test-catalog`);
export type TestCheckout = { id: string; kind: string; selection: string; credits: number; state: "pending" | "paid" | "declined"; amount_micros: number; created_at: string };
export const checkouts = (org: string) => call<TestCheckout[]>("GET", `orgs/${seg(org)}/billing/checkouts?limit=50`);
export const apiKeys = (org: string) => call<ApiKey[]>("GET", `orgs/${seg(org)}/api-keys`);
export const members = (org: string) => call<Member[]>("GET", `orgs/${seg(org)}/members`);

export const listJobs = (offset: number) => get<Job[]>(`jobs?limit=${PAGE_SIZE}&offset=${offset}`);
export const coverageJob = (id: string) => get<Job>(`coverage/jobs/${seg(id)}`);
export const missingItems = (id: string) => get<{ items: string[] }>(`coverage/jobs/${seg(id)}/missing`);
export const discrepancies = (id: string) => get<Discrepancies>(`coverage/jobs/${seg(id)}/discrepancies`);
export const contractReport = (id: string) => get<ContractCheck>(`contracts/${seg(id)}/report`);
export const costReport = (id: string) => get<CostReport>(`economics/jobs/${seg(id)}`);
export const auditStatus = (id: string) =>
  get<SampleAudit & { next_items?: string[]; seed?: string; started_at?: string }>(`contracts/${seg(id)}/audit`);

export const listProduct = (product: Product, offset: number) =>
  get<Page>(`${product}?limit=${PAGE_SIZE}&offset=${offset}`);

/** Read-only detail views per product: [title, path] pairs fetched for one resource. */
export const DETAIL: Record<Product, [string, (id: string) => string][]> = {
  failures: [],
  datasets: [
    ["Passport", (id) => `datasets/${seg(id)}/passport`],
    ["Lineage", (id) => `datasets/${seg(id)}/lineage`],
  ],
  transfers: [["Manifest and plan", (id) => `transfers/${seg(id)}`]],
  experiments: [
    ["Manifest", (id) => `experiments/${seg(id)}/manifest`],
    ["Comparison", (id) => `experiments/${seg(id)}/compare`],
  ],
  knowledge: [
    ["Status", (id) => `knowledge/${seg(id)}/status`],
    ["History", (id) => `knowledge/${seg(id)}/history`],
  ],
};
export const fetchDetail = (path: string) => get<unknown>(path);
