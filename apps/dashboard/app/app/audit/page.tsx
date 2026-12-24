import Link from "next/link";

import { AuditWorkbench } from "./workbench.tsx";

export const dynamic = "force-dynamic";

export default function AuditPage() {
  return <>
    <h1>Audit</h1>
    <p className="muted">Check every critical file and a committed random sample of the others, with an explicit risk limit. The manager and the observer each act with their own API key: the portal forwards it for each step and keeps nothing. <Link href="/app/keys">Create keys</Link> with the product <span className="mono">audit</span>.</p>
    <AuditWorkbench />
  </>;
}
