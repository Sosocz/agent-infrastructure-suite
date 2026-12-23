import type { Metadata } from "next";

import { openapi, operations } from "@/lib/openapi.ts";

import { PageHead } from "../site.tsx";

export const metadata: Metadata = { title: "API status" };
export const dynamic = "force-dynamic";

async function probe(path: string) {
  const base = process.env.AIS_API_URL;
  if (!base) return { ok: false, detail: "AIS_API_URL is not configured on this portal.", ms: 0 };
  const start = performance.now();
  try {
    const response = await fetch(new URL(path, base), { cache: "no-store", redirect: "error", signal: AbortSignal.timeout(5_000) });
    const body = await response.json().catch(() => ({})) as { status?: string; version?: string };
    return { ok: response.ok, detail: response.ok ? `${body.status ?? "ok"}${body.version ? " · version " + body.version : ""}` : `HTTP ${response.status}`,
      ms: Math.round(performance.now() - start) };
  } catch { return { ok: false, detail: "No response within 5 s.", ms: Math.round(performance.now() - start) }; }
}

export default async function Status() {
  const [health, ready, schema] = await Promise.all([probe("/v1/health"), probe("/v1/ready"), openapi()]);
  const rows: [string, { ok: boolean; detail: string; ms?: number }][] = [
    ["API process (/v1/health)", health],
    ["API and database (/v1/ready)", ready],
    ["OpenAPI document", schema ? { ok: true, detail: `${operations(schema).length} operations · OpenAPI ${schema.openapi}` } : { ok: false, detail: "Unavailable" }],
  ];
  return <section>
    <PageHead eyebrow="Status" title="API status" lead="Checked live by this portal's server when you load the page. There is no historical uptime record yet." />
    <div className="panel table-wrap" style={{ padding: 0 }}><table><tbody>
      {rows.map(([name, r]) => <tr key={name}><td><span className={`status-dot ${r.ok ? "ok" : "bad"}`} aria-hidden="true" />{name}</td>
        <td>{r.ok ? "Operational" : "Unavailable"}</td><td className="muted">{r.detail}</td><td className="num muted">{r.ms ? `${r.ms} ms` : ""}</td></tr>)}
    </tbody></table></div>
    <p className="muted small">Checked at {new Date().toISOString().replace("T", " ").slice(0, 19)} UTC.</p>
  </section>;
}
