"use server";

import { revalidatePath } from "next/cache";
import { executeDemo, type DemoResult } from "@/lib/playground.ts";
import { executeMission, type MissionResult } from "@/lib/verify-mission.ts";

export async function runExample(_: DemoResult, form: FormData): Promise<DemoResult> {
  if (form.get("consent") !== "on") return { error: "Confirm the metered API operation before running." };
  const base = process.env.AIS_API_URL;
  if (!base) return { error: "The operator must configure AIS_API_URL on the portal server." };
  const value = (name: string) => typeof form.get(name) === "string" ? form.get(name) as string : "";
  const result = await executeDemo(base, value("key"), value("example"), value("body"));
  revalidatePath("/app/billing");
  revalidatePath("/app");
  return result;
}


/** A full Verify mission with the visitor's own two keys: prepare, two observer proofs, decision, signed certificate. */
export async function runVerify(_: MissionResult, form: FormData): Promise<MissionResult> {
  if (form.get("consent") !== "on") return { error: "Confirm the metered API operations before running." };
  const base = process.env.AIS_API_URL;
  if (!base) return { error: "The operator must configure AIS_API_URL on the portal server." };
  const value = (name: string) => (typeof form.get(name) === "string" ? (form.get(name) as string).trim() : "");
  const [manager, observer, observerId] = [value("manager"), value("observer"), value("observer_id")];
  if (![manager, observer].every((k) => /^ais_[A-Za-z0-9_-]{8,128}$/.test(k))) return { error: "Give two API keys that start with ais_." };
  if (manager === observer) return { error: "The manager and the observer must be two different keys." };
  if (!/^[0-9a-f]{32}$/.test(observerId)) return { error: "Give the observer key's ID, shown under its name on the API keys page." };
  const result = await executeMission(base, manager, observer, observerId, "portal-" + crypto.randomUUID(), fetch, form.get("solo") === "on");
  revalidatePath("/app/billing");
  return result;
}
