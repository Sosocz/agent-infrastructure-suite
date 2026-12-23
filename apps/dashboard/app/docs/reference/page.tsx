import Link from "next/link";
import { Operations } from "./operations.tsx";
import { openapi, operations as list } from "@/lib/openapi.ts";

export const dynamic = "force-dynamic";

export default async function Reference({ searchParams }: { searchParams: Promise<{ q?: string }> }) {
  const q = (await searchParams).q;
  const schema = await openapi();
  const operations = list(schema);
  return <article className="doc" style={{ maxWidth: "none" }}>
    <p className="eyebrow">Interfaces</p><h1>API reference</h1>
    <p>These operations come directly from the connected server's OpenAPI schema. Use the API's <code>/docs</code> for request schemas and authenticated execution, or download <code>/openapi.json</code>.</p>
    <p><Link href="/docs">Quickstart</Link> · <Link href="/docs/mcp">MCP setup</Link> · <Link href="/playground">Run an example</Link></p>
    {!schema ? <p className="alert" role="alert">API schema unavailable. Configure AIS_API_URL on the portal server and check API readiness.</p> :
      <><p className="muted">{operations.length} operations · OpenAPI {schema.openapi}</p>
        <Operations operations={operations} schemas={schema.components?.schemas ?? {}} initial={typeof q === "string" ? q.slice(0, 200) : ""} /></>}
  </article>;
}

