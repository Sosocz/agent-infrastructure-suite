"use client";

import { useState } from "react";

export type Operation = { path: string; method: string; summary?: string; description?: string; tags?: string[];
  operationId?: string; parameters?: unknown; requestBody?: unknown; responses?: unknown };

export function Operations({ operations, schemas, initial = "" }: { operations: Operation[]; schemas: Record<string, unknown>; initial?: string }) {
  const [query, setQuery] = useState(initial);
  const [method, setMethod] = useState("");
  const visible = operations.filter(op => (!method || method === op.method) &&
    [op.path, op.summary, ...(op.tags ?? [])].join(" ").toLowerCase().includes(query.toLowerCase()));
  const tags = [...new Set(visible.map(op => op.tags?.[0] ?? "Platform"))].sort();
  return <>
    <div className="row"><label>Search operations <input type="search" value={query} onChange={event => setQuery(event.target.value)} placeholder="Product, endpoint or operation" /></label>
      <label>HTTP method <select value={method} onChange={event => setMethod(event.target.value)}><option value="">All methods</option>
        {["get", "post", "put", "patch", "delete"].map(value => <option value={value} key={value}>{value.toUpperCase()}</option>)}</select></label></div>
    <p className="muted" role="status">{visible.length} matching operations</p>
    {tags.map(tag => <section key={tag} className="panel"><h2>{tag}</h2>
      {visible.filter(op => (op.tags?.[0] ?? "Platform") === tag).map(op => <details key={op.method + op.path} className="endpoint">
        <summary><span className={`method ${op.method}`}>{op.method.toUpperCase()}</span><code>{op.path}</code><span className="muted small">{op.summary}</span></summary>
        <p>{op.summary ?? op.operationId}</p>{op.description ? <p>{op.description}</p> : null}
        {op.parameters ? <><h3>Parameters</h3><pre className="json">{JSON.stringify(op.parameters, null, 2)}</pre></> : null}
        {op.requestBody ? <><h3>Request body</h3><pre className="json">{JSON.stringify(op.requestBody, null, 2)}</pre></> : null}
        <h3>Responses</h3><pre className="json">{JSON.stringify(op.responses, null, 2)}</pre>
      </details>)}
    </section>)}
    <section className="panel"><h2>Component schemas</h2><p>Resolve each <code>#/components/schemas/Name</code> reference with its named schema below.</p>
      {Object.entries(schemas).filter(([name]) => !query || name.toLowerCase().includes(query.toLowerCase())).map(([name, value]) =>
        <details className="endpoint" key={name}><summary>{name}</summary><pre className="json">{JSON.stringify(value, null, 2)}</pre></details>)}
    </section>
  </>;
}

