import Link from "next/link";

import { SyncWorkspace } from "./workspace.tsx";

export const dynamic = "force-dynamic";

export default function SyncPage() {
  return <>
    <h1>Sync</h1>
    <p className="muted">Share work between agents: tasks claimed with fencing epochs, reviews by another agent, path reservations and messages. Each member acts with its own API key: the portal forwards it for each step and keeps nothing. <Link href="/app/keys">Create keys</Link> with the product <span className="mono">sync</span>.</p>
    <SyncWorkspace />
  </>;
}
