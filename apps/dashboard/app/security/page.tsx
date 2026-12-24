import type { Metadata } from "next";
import Link from "next/link";

import { PageHead } from "../site.tsx";

export const metadata: Metadata = { title: "Security" };

const ITEMS: [string, string][] = [
  ["Scoped keys, hashed at rest", "API keys carry a role and a list of products. Only their SHA-256 hash is stored; the secret is shown once. Revocation applies on the next call."],
  ["Separated roles", "Producer, observer and manager use different keys. Verify and Audit refuse an observer key created by the same member as the manager key."],
  ["Tenant isolation", "Mission data tables use PostgreSQL row-level security per organization. The API runtime role is meant to run without superuser or BYPASSRLS."],
  ["Signed, verifiable decisions", "Certificates are DSSE envelopes signed with Ed25519 keys that can be rotated and revoked. Verification works offline."],
  ["Session cookies", "The portal uses HTTP-only session cookies and calls the API from the server. Copy your key when you create it. The console displays it once."],
  ["Strict browser policy", "Every page allows only its own scripts, refuses to be shown inside another site and limits what is told to other sites."],
  ["Rate and authentication limits", "Sign-up, login and verification attempts are limited per client address and in total. Per-key and per-organization request limits are configurable."],
];

export default function Security() {
  return <section>
    <PageHead eyebrow="Security" title="How AIS protects your data and decisions"
      lead="What the software does today. It is pre-release: there is no external audit, certification or bug bounty yet, and this page does not claim one." />
    <div className="cells two" style={{ border: "1px solid var(--line)", borderRadius: 12, overflow: "hidden", borderBottom: 0 }}>
      {ITEMS.map(([t, d]) => <div className="cell" key={t}><h3>{t}</h3><p>{d}</p></div>)}
    </div>
    <h2 style={{ marginTop: 36 }}>Reporting a vulnerability</h2>
    <p className="muted">A public reporting address will be published with the operator's details before any public launch. Until then, report issues to the person who gave you access.</p>
    <p><Link href="/docs/self-hosting">Self-hosting hardening</Link> · <Link href="/docs/accounts">Keys and roles</Link></p>
  </section>;
}
