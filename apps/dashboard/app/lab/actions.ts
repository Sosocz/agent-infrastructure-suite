"use server";

import { runEngine, type Answer } from "@/lib/lab/catalogue.ts";
import type { Json } from "@/lib/lab/view.ts";

/** One or several inputs for the same engine, run one after the other. */
export async function runAll(id: string, payloads: Json[]): Promise<Answer[]> {
  const out: Answer[] = [];
  for (const payload of payloads.slice(0, 16)) {
    const answer = await runEngine(String(id), JSON.stringify(payload));
    out.push(answer);
    if ("error" in answer) break;
  }
  return out;
}
