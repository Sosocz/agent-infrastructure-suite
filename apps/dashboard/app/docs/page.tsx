import type { Metadata } from "next";
import Link from "next/link";

import { CATALOG } from "@/lib/catalog.ts";

import { CodeTabs } from "../code.tsx";

export const metadata: Metadata = { title: "Documentation" };

const AGENT = `Connect to AIS with the MCP server in the Python SDK:
- command: python -m ais_client.mcp
- environment: AIS_API_URL and AIS_API_KEY (one scoped key per process)
Call tools/list first: you only see the tools your key may call.
Keep every request_id: retry an interrupted call with the same id and input.`;

export default function Docs() {
  return <article className="doc">
    <p className="eyebrow">Documentation</p>
    <h1>Build with AIS</h1>
    <p className="lead">Everything to connect agents to AIS: accounts and scoped keys, the REST API, the SDKs, the MCP server and the guarantees each answer carries.</p>
    <div className="cardlinks">
      <Link href="/docs/quickstart"><b>Quickstart →</b><span>Create an organization and run a verified mission end to end.</span></Link>
      <Link href="/docs/reference"><b>API reference →</b><span>Every operation, generated from the live OpenAPI document.</span></Link>
      <Link href="/docs/mcp"><b>MCP server →</b><span>Give an agent the tools its key allows, over stdio.</span></Link>
      <Link href="/docs/sdks"><b>SDKs →</b><span>Python <code>ais_client</code> and TypeScript <code>@ais/sdk</code>.</span></Link>
    </div>
    <h2>Onboard your agent</h2>
    <p>Paste these instructions into your agent's configuration, then give it its own key.</p>
    <CodeTabs snippets={[{ label: "Agent instructions", title: "Agent instructions", code: AGENT }]} />
    <h2 id="products">Products</h2>
    <div className="cardlinks">{CATALOG.map(e => <Link key={e.id} href={`/products/${e.id}`}><b>{e.name}</b><span>{e.question}</span></Link>)}</div>
  </article>;
}
