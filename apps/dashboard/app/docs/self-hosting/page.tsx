import type { Metadata } from "next";

import { CodeTabs } from "../../code.tsx";

export const metadata: Metadata = { title: "Self-hosting" };

const COMPOSE = `$env:AIS_POSTGRES_PASSWORD = "<random>"; $env:AIS_DB_PASSWORD = "<another random>"
docker compose --profile dashboard up --build
# API http://127.0.0.1:8000 (OpenAPI at /docs), portal http://127.0.0.1:3000`;

const LOCAL = `# Everything on loopback, with a dedicated *_test database and a seeded demo organization
python apps/dashboard/local/stack.py          # API + portal
python apps/dashboard/local/stack.py --dev    # portal with next dev`;

const VARS: [string, string][] = [
  ["DATABASE_URL", "PostgreSQL 17 connection for the API"],
  ["AIS_SIGNING_KEY_DIR", "Private directory with the Ed25519 issuer keys (init with python -m backend.admin signing-key init)"],
  ["AIS_PLANS_FILE", "JSON plan catalogue: quotas, products, prices"],
  ["AIS_DEV_MODE", "1 returns one-time tokens in responses. Development only"],
  ["AIS_API_URL", "Portal: API base URL"],
  ["AIS_PORTAL_INSECURE_COOKIES", "Portal: 1 drops the Secure cookie flag. Plain-HTTP loopback only"],
  ["AIS_DEMO_MANAGER_KEY", "Portal: optional key for the public live examples on the home page"],
];

export default function SelfHosting() {
  return <article className="doc">
    <p className="eyebrow">Operate</p><h1>Self-hosting</h1>
    <p className="lead">A stateless FastAPI service on PostgreSQL 17, and this portal as a standalone Next.js server that talks only to the API.</p>
    <h2>Docker Compose</h2>
    <CodeTabs snippets={[{ label: "PowerShell", code: COMPOSE }]} />
    <h2>Local development stack</h2>
    <CodeTabs snippets={[{ label: "Shell", code: LOCAL }]} />
    <h2>Configuration</h2>
    <div className="table-wrap"><table><thead><tr><th>Variable</th><th>Purpose</th></tr></thead>
      <tbody>{VARS.map(([k, v]) => <tr key={k}><td className="mono">{k}</td><td>{v}</td></tr>)}</tbody></table></div>
    <div className="callout warn">Run the API with a database role without superuser or BYPASSRLS. Migrations, key rotation and grants use operator credentials (<code>python -m backend.admin grant-runtime</code>).</div>
  </article>;
}
