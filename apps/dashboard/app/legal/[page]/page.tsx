import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { LICENSES } from "@/lib/licenses.ts";

import { PageHead } from "../../site.tsx";

const PAGES: Record<string, string> = { terms: "Terms of service", privacy: "Privacy policy", licenses: "Open-source licences" };

export async function generateMetadata({ params }: { params: Promise<{ page: string }> }): Promise<Metadata> {
  const title = PAGES[(await params).page];
  return title ? { title } : {};
}

export default async function Legal({ params }: { params: Promise<{ page: string }> }) {
  const page = (await params).page;
  if (!Object.hasOwn(PAGES, page)) notFound();
  if (page === "licenses") return <section>
    <PageHead eyebrow="Legal" title="Open-source licences" lead={`${LICENSES.length} third-party components with their declared licence, from the locked Python and npm dependencies and the bundled fonts.`} />
    <div className="panel table-wrap" style={{ padding: 0 }}><table><thead><tr><th>Component</th><th>Version</th><th>Source</th><th>Licence</th></tr></thead>
      <tbody>{LICENSES.map(l => <tr key={l.ecosystem + l.name + l.version}><td>{l.name}</td><td className="mono">{l.version}</td><td className="muted">{l.ecosystem}</td><td>{l.license}</td></tr>)}</tbody></table></div>
    <p className="muted small">See <code>third-party-licenses/NOTICES.txt</code> for dependencies and <code>app/fonts/OFL-NOTICE.txt</code> for the bundled Geist fonts.</p>
  </section>;
  return <section className="doc">
    <PageHead eyebrow="Legal" title={PAGES[page]} />
    <div className="callout warn"><b>Not yet published.</b> This document needs the operator's legal entity, contact details, jurisdiction and data-processing terms, which have not been provided. No terms are offered here until they are, and none should be assumed.</div>
    {page === "privacy" ? <><h2>What the software stores today</h2>
      <ul className="plain">
        <li>Account email, a password hash, organization memberships and sessions.</li>
        <li>API key names, roles, products and key hashes (never the key itself).</li>
        <li>What your agents and observers send to the API: missions, events, digests, records.</li>
        <li>Per-month usage counters for quotas and billing previews.</li>
      </ul>
      <p className="muted">This is a technical description, not a privacy policy.</p></> : null}
    <p><Link href="/security">Security</Link> · <Link href="/legal/licenses">Open-source licences</Link></p>
  </section>;
}
