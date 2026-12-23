import "server-only";

export type Operation = { path: string; method: string; summary?: string; description?: string; tags?: string[];
  operationId?: string; parameters?: unknown; requestBody?: unknown; responses?: unknown };
export type Schema = { openapi: string; info?: { version?: string };
  paths: Record<string, Record<string, Omit<Operation, "path" | "method">>>; components?: { schemas?: Record<string, unknown> } };

const METHODS = new Set(["get", "post", "put", "patch", "delete"]);

/** The OpenAPI document served by the configured AIS API, or undefined when it is unreachable. */
export async function openapi(): Promise<Schema | undefined> {
  if (!process.env.AIS_API_URL) return undefined;
  try {
    const response = await fetch(new URL("/openapi.json", process.env.AIS_API_URL), {
      cache: "no-store", redirect: "error", signal: AbortSignal.timeout(10_000),
    });
    return response.ok ? await response.json() as Schema : undefined;
  } catch { return undefined; }
}

export function operations(schema: Schema | undefined): Operation[] {
  return Object.entries(schema?.paths ?? {}).flatMap(([path, entries]) =>
    Object.entries(entries).filter(([method]) => METHODS.has(method)).map(([method, op]) => ({ path, method, ...op })));
}
