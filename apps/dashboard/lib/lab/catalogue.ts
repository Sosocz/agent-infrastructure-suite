import "server-only";

import { cache } from "react";

import snapshot from "./snapshot.json" with { type: "json" };
import { readCatalogue, type Catalogue, type Json } from "./view.ts";

/** Address of the local engine service, `python research/next/serve.py`. Without it the frozen snapshot is shown. */
const base = () => process.env.AIS_LAB_URL?.replace(/\/$/, "");

/** Read again at each request: an engine added to the service appears without rebuilding the portal. */
export const catalogue = cache(async (): Promise<Catalogue & { live: boolean }> => {
  const url = base();
  if (url) try {
    const answer = await fetch(url + "/catalogue", { cache: "no-store", signal: AbortSignal.timeout(4000) });
    if (answer.ok) return { ...readCatalogue(await answer.json()), live: true };
  } catch { /* the snapshot below is announced on the page */ }
  return { ...readCatalogue(snapshot), live: false };
});

export type Answer = { result: Json; receipt: Record<string, string> } | { error: string };

export async function runEngine(id: string, payload: string): Promise<Answer> {
  const url = base();
  if (!url) return { error: "The engine service is not configured on this portal." };
  if (!/^[a-z][a-z0-9_]*$/.test(id) || payload.length > 900_000) return { error: "invalid_request" };
  try {
    const answer = await fetch(`${url}/run/${id}`, { method: "POST", body: payload, cache: "no-store", signal: AbortSignal.timeout(25_000) });
    return await answer.json() as Answer;
  } catch { return { error: "The engine service does not answer." }; }
}
