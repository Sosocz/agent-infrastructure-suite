import Link from "next/link";
import { PageHead } from "../site.tsx";

export const metadata = { title: "Support" };

export default function Support() {
  return <article className="doc">
    <PageHead eyebrow="Pilot support" title="Troubleshoot a mission" lead="Start with the API status and the error returned by your request." />
    <h2>Connection or timeout</h2>
    <p>Check <Link href="/status">API readiness</Link>. For idempotent operations, reuse the request ID and the original payload after an interruption.</p>
    <h2>Access or usage</h2>
    <p>Check the active organization, <Link href="/app/keys">key role and grants</Link>, then <Link href="/app/billing">usage and quotas</Link>.</p>
    <h2>Contact the pilot operator</h2>
    <p>Send the operation name, HTTP status, time and request ID to the person who provisioned your local instance. Keep keys, cookies and private mission data out of reports.</p>
    <Link href="/docs/errors">Error reference →</Link>
  </article>;
}
