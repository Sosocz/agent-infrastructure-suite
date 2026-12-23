import type { Metadata } from "next";

export const metadata: Metadata = { title: "Errors & recovery" };

const ROWS: [string, string, string][] = [
  ["401 / 403", "Key invalid, revoked, or missing the role or product grant.", "Check the key's status, role and products in the console."],
  ["402", "Not enough platform credits for this metered operation.", "Check the organization's credit balance and the operation cost."],
  ["409", "Request identity conflict: same request_id, different input.", "Restore the original input, or use a new request_id for a new operation."],
  ["422", "Body does not match the schema.", "Validate it against the live API reference."],
  ["429", "Quota, rate or concurrency limit reached.", "Read Retry-After and the quota in Usage before retrying."],
  ["503", "API, database or optional solver unavailable.", "Retry later with the same request_id."],
  ["Timeout", "The operation may already have committed.", "Retry with the identical request_id and input to read the committed result."],
];

export default function Errors() {
  return <article className="doc">
    <p className="eyebrow">Guarantees</p><h1>Errors & recovery</h1>
    <p className="lead">Every error carries an HTTP status and a stable machine code. Operations are idempotent under their request identity.</p>
    <div className="table-wrap"><table><thead><tr><th>Status</th><th>Meaning</th><th>What to do</th></tr></thead>
      <tbody>{ROWS.map(([s, m, d]) => <tr key={s}><td className="mono">{s}</td><td>{m}</td><td>{d}</td></tr>)}</tbody></table></div>
    <div className="callout warn">An interrupted response can follow a committed operation. Never retry with a new <code>request_id</code> to "make sure": that creates a second operation.</div>
  </article>;
}
