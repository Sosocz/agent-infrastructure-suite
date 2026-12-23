import type { Metadata } from "next";

import { CodeTabs } from "../../code.tsx";

export const metadata: Metadata = { title: "Certification modes" };

const STAT = `POST /v1/contracts
{"job_id": "…", "minimum_coverage": "0.95",
 "certification": {"mode": "statistical", "risk_limit": "0.05"}}`;

export default function Certification() {
  return <article className="doc">
    <p className="eyebrow">Guarantees</p><h1>Certification modes</h1>
    <p className="lead">Two guarantees exist and are never mixed. Exhaustive is the default; statistical is chosen in the contract before the mission starts.</p>
    <div className="table-wrap"><table>
      <thead><tr><th></th><th>Exhaustive (default)</th><th>Statistical (opt-in)</th></tr></thead>
      <tbody>
        <tr><td>What is checked</td><td>every item needs its own observer proof</td><td>a random sample drawn in a committed order</td></tr>
        <tr><td>Guarantee</td><td>exact: coverage is counted, not estimated</td><td>probability of certifying a false coverage claim at most <code>risk_limit</code></td></tr>
        <tr><td>When chosen</td><td>always, unless the contract says otherwise</td><td>in the contract, before the mission starts; cannot change later</td></tr>
        <tr><td>Critical items</td><td>proved one by one</td><td>still proved one by one, never sampled</td></tr>
        <tr><td>Signed format</td><td>certificate v1</td><td>certificate v2 with the stated guarantee</td></tr>
      </tbody></table></div>
    <h2>Statistical certification</h2>
    <CodeTabs snippets={[{ label: "HTTP", title: "Contract with statistical mode", code: STAT }]} />
    <ol className="steps">
      <li>The agent works and reports as usual.</li>
      <li>The manager starts the audit. The server draws a 32-byte seed, publishes its digest and freezes the mission: agent events are refused from then on.</li>
      <li>The observer checks items in the committed order <code>SHA-256(seed ‖ item)</code>. Labels are final: a changed verdict is refused with <code>409 audit_label_fixed</code>.</li>
      <li>The audit ends <code>certified</code>, <code>proved</code>, <code>refuted</code> or stays <code>continue</code>, which becomes a violation at closure.</li>
    </ol>
    <p>Method: a prior–posterior-ratio confidence sequence for sampling without replacement (Waudby-Smith & Ramdas), valid when the result is looked at after every check.</p>
    <h2>What the guarantee does not cover</h2>
    <ul className="plain">
      <li><b>One audit.</b> <code>risk_limit</code> bounds this audit only. Re-auditing after a failure spends new risk; campaigns refuse a draw once their budget is spent.</li>
      <li><b>The population, not a subset.</b> "At most 9 defects among 1,000" says nothing about 10 chosen items.</li>
      <li><b>Bytes outside AIS.</b> The freeze stops events in AIS, not files elsewhere. Check the frozen digests.</li>
      <li><b>Correct checks.</b> A wrong checker gives a wrong certificate with a valid signature. A signature proves origin, not truth.</li>
    </ul>
    <h2>Certificates</h2>
    <p>Closed missions export a DSSE envelope signed with Ed25519 over canonical JSON claims. Verify it offline with the TypeScript SDK's <code>verifyCertificateOffline</code>.</p>
  </article>;
}
