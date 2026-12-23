"use server";

import { EXAMPLES, executeDemo, type DemoResult } from "@/lib/playground.ts";
import { executeMission, type MissionResult } from "@/lib/verify-mission.ts";

const OFF = "The live demonstration is not enabled on this deployment. Use the playground with your own key.";

/**
 * Runs one of the fixed public examples with the operator's demonstration key (AIS_DEMO_MANAGER_KEY).
 * Visitors cannot change the request body, the destination or the key. Without that key the live run is off.
 */
export async function runHero(example: string): Promise<DemoResult> {
  const base = process.env.AIS_API_URL;
  const key = process.env.AIS_DEMO_MANAGER_KEY;
  if (!base || !key) return { error: OFF };
  if (!Object.hasOwn(EXAMPLES, example)) return { error: "Select a supported example." };
  const body = { request_id: "site-" + crypto.randomUUID(), ...EXAMPLES[example as keyof typeof EXAMPLES].body };
  return executeDemo(base, key, example, JSON.stringify(body));
}

/** Runs the fixed Verify mission. It needs a second, separate observer key. */
export async function runMission(): Promise<MissionResult> {
  const { AIS_API_URL: base, AIS_DEMO_MANAGER_KEY: manager, AIS_DEMO_OBSERVER_KEY: observer, AIS_DEMO_OBSERVER_ID: id } = process.env;
  if (!base || !manager || !observer || !id) return { error: OFF };
  return executeMission(base, manager, observer, id, "site-" + crypto.randomUUID());
}
