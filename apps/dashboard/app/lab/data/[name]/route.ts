import { catalogue } from "@/lib/lab/catalogue.ts";

/** The measured file itself, byte for byte. */
export async function GET(_: Request, { params }: { params: Promise<{ name: string }> }) {
  const [{ name }, { results }] = await Promise.all([params, catalogue()]);
  if (!Object.hasOwn(results, name)) return Response.json({ error: "not_found" }, { status: 404 });
  return new Response(results[name]!.text, { headers: { "content-type": "application/json; charset=utf-8", "x-content-type-options": "nosniff", "content-disposition": `inline; filename="${name}.json"` } });
}
