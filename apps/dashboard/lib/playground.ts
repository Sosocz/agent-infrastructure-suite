/** Fixed destinations. Credentials only reach the operator-configured AIS API. */
export const EXAMPLES = {
  independence: {
    title: "Shared evidence origins", path: "independence/analyze",
    description: "Three reviewers share two declared sources. See the selected disjoint evidence and its bounds.",
    body: { graph: { review_a: ["source_a"], review_b: ["source_a"], review_c: ["source_b"] },
      origins: { source_a: "document-a", source_b: "document-b" }, evidence: ["review_a", "review_b", "review_c"] },
  },
  topology: {
    title: "A constrained agent schedule", path: "topology/solve",
    description: "Assign preparation and checking to two workers within a declared budget and deadline.",
    body: { tasks: { prepare: { parents: [], options: { worker_a: { duration: 2, cost: 3 }, worker_b: { duration: 4, cost: 1 } } },
      check: { parents: ["prepare"], options: { worker_a: { duration: 2, cost: 2 }, worker_b: { duration: 1, cost: 3 } } } },
      deadline: 6, budget: 6 },
  },
} as const;

export type DemoResult = { error?: string; output?: string; status?: number; elapsedMs?: number };
export async function executeDemo(base: string, key: string, example: string, raw: string,
  send: typeof fetch = fetch): Promise<DemoResult> {
  if (!(example in EXAMPLES) || !Object.hasOwn(EXAMPLES, example)) return { error: "Select a supported example." };
  if (!/^ais_[A-Za-z0-9_-]{43}$/.test(key)) return { error: "Enter a valid scoped AIS API key." };
  if (new TextEncoder().encode(raw).length > 16_384) return { error: "Example JSON must fit in 16 KiB." };
  let body: Record<string, unknown>;
  try {
    body = JSON.parse(raw) as Record<string, unknown>;
    if (!body || Array.isArray(body) || typeof body !== "object" || typeof body.request_id !== "string"
      || !/^[A-Za-z0-9._:-]{1,128}$/.test(body.request_id)) throw new Error();
  } catch { return { error: "Supply a JSON object with a request_id." }; }
  const exampleSpec = EXAMPLES[example as keyof typeof EXAMPLES];
  const start = performance.now();
  try {
    const response = await send(new URL("/v1/" + exampleSpec.path, base), {
      method: "POST", headers: { "X-API-Key": key, "Content-Type": "application/json" },
      body: JSON.stringify(body), cache: "no-store", redirect: "error", signal: AbortSignal.timeout(15_000),
    });
    const elapsedMs = Math.round(performance.now() - start);
    if (!response.ok) {
      // Raw upstream errors can contain submitted input. Return only HTTP status.
      return { status: response.status, elapsedMs, error: response.status === 409
        ? "Request identity conflict. Restore the original input or start a new operation."
        : response.status === 402 ? "Insufficient platform credits. Check your organization's usage and credit balance."
        : response.status === 503 ? "The API or its optional solver is unavailable."
        : response.status === 401 || response.status === 403 ? "The key is invalid, revoked or lacks the required manager role and product scope."
        : response.status === 429 ? "The API quota or concurrent compute limit was reached."
        : "The API refused this request. Check the request schema in the API reference." };
    }
    const result = await response.json();
    return { output: JSON.stringify(result, null, 2), status: response.status, elapsedMs };
  } catch { return { error: "Response unavailable. The operation may have committed. Keep the same request_id and input when checking its outcome." }; }
}

