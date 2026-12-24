import "server-only";

export type Operation = { path: string; method: string; summary?: string; description?: string; tags?: string[];
  operationId?: string; parameters?: unknown; requestBody?: unknown; responses?: unknown };
export type Schema = { openapi: string; info?: { version?: string };
  paths: Record<string, Record<string, Omit<Operation, "path" | "method">>>; components?: { schemas?: Record<string, unknown> } };

const METHODS = new Set(["get", "post", "put", "patch", "delete"]);

let kept: { at: number; schema: Schema } | undefined;

/**
 * The OpenAPI document served by the configured AIS API, or undefined when it is unreachable. A copy is kept five
 * minutes, so a slow API does not hold every page; once a copy exists a refresh waits at most 3 s and falls back to it.
 */
export async function openapi(): Promise<Schema | undefined> {
  if (!process.env.AIS_API_URL) return undefined;
  if (kept && Date.now() - kept.at < 300_000) return kept.schema;
  try {
    const response = await fetch(new URL("/openapi.json", process.env.AIS_API_URL), {
      cache: "no-store", redirect: "error", signal: AbortSignal.timeout(kept ? 3_000 : 10_000),
    });
    if (!response.ok) return kept?.schema;
    kept = { at: Date.now(), schema: await response.json() as Schema };
    return kept.schema;
  } catch { return kept?.schema; }
}

export function operations(schema: Schema | undefined): Operation[] {
  return Object.entries(schema?.paths ?? {}).flatMap(([path, entries]) =>
    Object.entries(entries).filter(([method]) => METHODS.has(method)).map(([method, op]) => ({ path, method, ...op })));
}
