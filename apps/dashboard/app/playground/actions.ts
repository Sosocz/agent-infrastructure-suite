"use server";

import { revalidatePath } from "next/cache";
import { executeDemo, type DemoResult } from "@/lib/playground.ts";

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

