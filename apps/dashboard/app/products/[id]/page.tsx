import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { entry } from "@/lib/catalog.ts";
import { CONCEPTS } from "@/lib/concepts.ts";
import { openapi, operations } from "@/lib/openapi.ts";

import { CodeTabs } from "../../code.tsx";
import { Levels } from "../../site.tsx";

export const dynamic = "force-dynamic";


export async function generateMetadata({ params }: { params: Promise<{ id: string }> }): Promise<Metadata> {
  const item = entry((await params).id);
  return item ? { title: item.name, description: item.question } : {};
}

const NAME_IN_MATRIX: Record<string, string> = { verify: "Verify", audit: "Audit", transfer: "Transfer", sync: "Sync",
  independence: "Independence", topology: "Topology" };

export default async function Product({ params }: { params: Promise<{ id: string }> }) {
  const item = entry((await params).id);
  if (!item) notFound();
  const schema = await openapi();
  const ops = operations(schema).filter(op => op.tags?.some(t => item.tags.includes(t)));
  const concepts = CONCEPTS.filter(c => (c.produits as readonly string[]).includes(NAME_IN_MATRIX[item.id] ?? "-"));
  const [first] = item.routes;
  const [method, path] = first.split(" ");
  const curl = `curl -X ${method} "$AIS_API_URL${path}" \\\n  -H "X-API-Key: $AIS_API_KEY"` +
    (method === "POST" ? ` \\\n  -H "Content-Type: application/json" \\\n  -d @request.json` : "");
  return <section>
    <p className="eyebrow"><Link href="/products" style={{ textDecoration: "none" }}>Products</Link> / {item.category}</p>
    <div className="split lean" style={{ alignItems: "center" }}>
      <div>
        <h1 style={{ fontSize: "clamp(32px,4.5vw,46px)", letterSpacing: "-.03em", fontWeight: 500 }}>{item.name}</h1>
        <p className="lead" style={{ color: "var(--text)" }}>{item.question}</p>
        <p className="muted">{item.description}</p>
        <div className="row" style={{ marginTop: 20 }}>
          <Link href="/signup" className="button">Get an API key</Link>
          {item.playground ? <Link href="/playground" className="button secondary">Try it live</Link> : null}
          <Link href={item.docs ?? "/docs/reference"} className="button ghost">Documentation →</Link>
        </div>
      </div>
      <CodeTabs snippets={[{ label: "cURL", code: curl }, { label: "Routes", code: item.routes.join("\n") }]} />
    </div>

    <div className="callout warn" style={{ marginTop: 36 }}><b>What this does not prove.</b> {item.limit}</div>

    <div className="split" style={{ marginTop: 36 }}>
      <div>
        <h2>Interfaces</h2>
        <ul className="plain">
          <li>REST under the routes listed here, with a scoped key that grants <code>{item.id === "contract" ? "contracts" : item.id}</code>.</li>
          <li>Python <code>ais_client</code> and TypeScript <code>@ais/sdk</code>.</li>
          <li>{item.mcp ? <>MCP tool <code>{item.mcp}</code> among others, filtered by the key's role.</> : <>MCP tools listed according to the key's role and grants.</>}</li>
        </ul>
      </div>
      <div>
        <h2>Research behind it</h2>
        {concepts.length ? <ul className="plain">{concepts.map(c => <li key={c.id} className="row" style={{ gap: 10 }}>
          <Levels value={c.niveau} /> <span>{c.nom}</span> <span className="muted small">level {c.niveau}</span></li>)}</ul>
          : <p className="muted">This module predates the concept matrix. Its behaviour is covered by the API test suite.</p>}
        <p><Link href="/research">Maturity scale and proofs →</Link></p>
      </div>
    </div>

    <h2 style={{ marginTop: 40 }}>Operations</h2>
    {!schema ? <p className="alert neutral">The live API schema is unavailable right now. The <Link href="/docs/reference">API reference</Link> shows it when the API is reachable.</p>
      : <><p className="muted small">{ops.length} operations, read from the live OpenAPI document ({item.tags.join(", ")}).</p>
        <div className="panel" style={{ paddingTop: 6 }}>{ops.map(op => <details key={op.method + op.path} className="endpoint">
          <summary><span className={`method ${op.method}`}>{op.method.toUpperCase()}</span><code>{op.path}</code><span className="muted small">{op.summary}</span></summary>
          {op.description ? <p className="muted">{op.description}</p> : null}
          <p className="small"><Link href={`/docs/reference?q=${encodeURIComponent(op.path)}`}>Schema in the reference →</Link></p>
        </details>)}</div></>}
  </section>;
}
