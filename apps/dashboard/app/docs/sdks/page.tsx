import type { Metadata } from "next";

import { CodeTabs } from "../../code.tsx";

export const metadata: Metadata = { title: "SDKs" };

const PY = `pip install ./sdk/python

from ais_client import AccountClient, Client

account = AccountClient(API_URL)          # session: sign-up, organizations, keys, usage
ais = Client(API_URL, API_KEY)            # one role per instance

ais.solve_topology({...})                 # Topology
ais.analyze_independence({...})           # Independence
ais.failures.record(task=..., environment=..., model=..., method=..., cause=...)
ais.datasets.register(...)                # Dataset Passport: bytes, licence, source`;

const TS = `import { AccountClient, Client, verifyCertificateOffline } from "@ais/sdk";

const ais = new Client(process.env.AIS_API_URL!, process.env.AIS_MANAGER_KEY!);
const job = await ais.createJob({ "ticket-1": 1, "ticket-2": 1 }, "Support backlog");
const report = await ais.report(job.id);`;

export default function SDKs() {
  return <article className="doc">
    <p className="eyebrow">Interfaces</p><h1>Python & TypeScript SDKs</h1>
    <p className="lead">Both clients cover the same surface. Errors carry the HTTP status and a stable machine code.</p>
    <CodeTabs snippets={[{ label: "Python", code: PY }, { label: "TypeScript", code: TS }]} />
    <h2>Python — <code>ais_client</code></h2>
    <ul className="plain">
      <li>Python 3.12 or later. <code>AccountClient(url)</code> handles sign-up, login, organizations, members, invitations, API keys, usage and invoice preview.</li>
      <li><code>Client(url, api_key)</code>: mission methods (<code>create_job</code>, <code>record</code>, <code>close_job</code>, <code>coverage</code>, <code>missing</code>, <code>report</code>, <code>costs</code>, <code>start_audit</code>, <code>export_certificate</code>…) and namespaces <code>failures</code>, <code>datasets</code>, <code>transfers</code>, <code>experiments</code>, <code>knowledge</code>.</li>
      <li>Errors raise <code>APIError(status, code)</code>, for example <code>quota_exceeded</code> or <code>audit_started</code>.</li>
      <li>Plain HTTP is refused except on loopback addresses.</li>
    </ul>
    <h2>TypeScript — <code>@ais/sdk</code></h2>
    <ul className="plain">
      <li>Node 24 or later, server-side only. Never ship an API key to a browser.</li>
      <li>Same surface in camelCase, plus <code>verifyCertificateOffline</code> to check signed certificates without calling AIS.</li>
    </ul>
  </article>;
}
