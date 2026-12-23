"use client";

import { useActionState, useEffect, useState } from "react";
import { EXAMPLES, type DemoResult } from "@/lib/playground.ts";
import { runExample } from "./actions.ts";

type Example = keyof typeof EXAMPLES;
function input(example: Example, id: string) {
  return JSON.stringify({ request_id: id, ...EXAMPLES[example].body }, null, 2);
}
export function Playground() {
  const [example, setExample] = useState<Example>("independence");
  const [body, setBody] = useState(() => input("independence", "replace-with-unique-id"));
  useEffect(() => { setBody(input("independence", crypto.randomUUID())); }, []);
  const [state, action, pending] = useActionState<DemoResult, FormData>(runExample, {});
  // The action result belongs to the example that was submitted, not to the one selected now.
  const [ranFor, setRanFor] = useState<Example | null>(null);
  const current = ranFor === example ? state : {};
  return <div className="workbench">
    <form action={action} className="form panel" style={{ marginTop: 0 }} onSubmit={() => setRanFor(example)}>
      <label>Example<select name="example" value={example} disabled={pending} onChange={event => {
        const next = event.target.value as Example;
        setExample(next); setBody(input(next, crypto.randomUUID()));
      }}>{Object.entries(EXAMPLES).map(([id, spec]) => <option value={id} key={id}>{spec.title}</option>)}</select></label>
      <p className="muted">{EXAMPLES[example].description}</p>
      <p className="mono">POST /v1/{EXAMPLES[example].path}</p>
      <label>Manager API key with this product scope<input name="key" type="password" autoComplete="off" required maxLength={128} placeholder="ais_…" /></label>
      <label>Request JSON<textarea name="body" className="mono" rows={18} value={body} maxLength={16384} required disabled={pending} onChange={event => setBody(event.target.value)} /></label>
      <button type="button" className="secondary" disabled={pending} onClick={() => setBody(input(example, crypto.randomUUID()))}>Reset input with a new request ID</button>
      <label className="check"><input name="consent" type="checkbox" required /> Run this metered operation and store its result in my key's organization.</label>
      <button disabled={pending}>{pending ? "Waiting for AIS…" : "Run against AIS"}</button>
    </form>
    <section className="panel result" style={{ marginTop: 0 }} aria-live="polite" aria-busy={pending}><h2>API response{ranFor ? <span className="muted small" style={{ fontWeight: 400 }}> · {EXAMPLES[ranFor].title}</span> : null}</h2>
      {ranFor && ranFor !== example && !pending ? <p className="muted">The last response was for “{EXAMPLES[ranFor].title}”. Run this example to see its own response.</p> : null}
      {pending ? <p>Request in progress. Keep this page open until the response arrives.</p> : null}
      {current.error ? <p className="alert" role="alert">{current.error}</p> : null}
      {current.status ? <p className="mono">HTTP {current.status} · API round trip {current.elapsedMs} ms</p> : null}
      {current.output ? <pre className="json" tabIndex={0}>{current.output}</pre> : !current.error && (!ranFor || ranFor === example) ? <p className="muted">Run an example to see the server's actual decision and bounds.</p> : null}
      <p className="muted">An interrupted response can follow a committed operation. Retry with the identical request ID and payload. Starting a new ID creates a separate operation.</p>
    </section>
  </div>;
}

