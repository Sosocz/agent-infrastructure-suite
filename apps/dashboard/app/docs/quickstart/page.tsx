import type { Metadata } from "next";
import Link from "next/link";

import { CodeTabs } from "../../code.tsx";

export const metadata: Metadata = { title: "Quickstart" };

const PY = `import os
import hashlib

from ais_client import Client

# Use separate processes in production.
manager = Client(os.environ["AIS_API_URL"], os.environ["AIS_MANAGER_KEY"])
agent = Client(os.environ["AIS_API_URL"], os.environ["AIS_AGENT_KEY"])
observer = Client(os.environ["AIS_API_URL"], os.environ["AIS_OBSERVER_KEY"])

job = manager.create_mission(
    {"items": {"invoice-001": 1, "invoice-002": 1}, "name": "Invoices"},
    {"minimum_coverage": "1"}
)["id"]
agent.record({"event_id": "claim-1", "job_id": job, "data": {"items": [
    {"item": "invoice-001", "status": "success"},
    {"item": "invoice-002", "status": "success"}]}})

# The independent observer checks actual artifact bytes before recording evidence.
# DIGEST_1 is the SHA-256 of invoice-001's artifact after that check.
DIGEST_1 = hashlib.sha256(b"contents of invoice-001").hexdigest()
observer.record({"event_id": "proof-1", "job_id": job, "data": {"items": [
    {"item": "invoice-001", "status": "success", "sha256": DIGEST_1}]}})
manager.close_job(job)
assert manager.report(job)["decision"] == "reject"  # invoice-002 lacks evidence
assert manager.replay(job)["matches"]`;

const INSTALL = `pip install ./sdk/python          # from the reviewed source distribution
export AIS_API_URL=https://api.example.com
export AIS_MANAGER_KEY=...   # one secret per process
export AIS_AGENT_KEY=...
export AIS_OBSERVER_KEY=...`;

export default function Quickstart() {
  return <article className="doc">
    <p className="eyebrow">Get started</p><h1>Your first verifiable mission</h1>
    <p className="lead">Connect your agents to an AIS API. Producing work, verifying it and managing the mission use distinct credentials.</p>
    <h2>1. Set up an organization</h2>
    <ol className="steps">
      <li><Link href="/signup">Create an account</Link> and verify your address. Email delivery depends on the operator's deployment.</li>
      <li><Link href="/app/keys">Create scoped keys</Link>: an <b>agent</b> key records claims, an <b>observer</b> key records independent evidence, a <b>manager</b> key prepares and finalizes work.</li>
      <li>Invite a second member for the observer key. Verify and Audit refuse an observer created by the manager's own member.</li>
    </ol>
    <h2>2. Install and configure</h2>
    <CodeTabs snippets={[{ label: "Shell", title: "Install", code: INSTALL }]} />
    <h2>3. Run an exhaustive mission</h2>
    <p>The mission and its contract are created atomically before any event. The example uses the Coverage and Contract modules that the six products build on.</p>
    <CodeTabs snippets={[{ label: "Python", title: "quickstart.py", code: PY }]} />
    <div className="callout info">The decision is <code>reject</code> because one item has a claim and no proof. Missing evidence never counts as success. <code>replay</code> recomputes the decision from the recorded events.</div>
    <h2>4. Look at it in the console</h2>
    <p>Open <Link href="/app/missions">Missions</Link>: coverage, unproven items, the contract decision and costs appear for the same mission.</p>
    <h2>Next</h2>
    <div className="cardlinks">
      <Link href="/docs/certification"><b>Certification modes →</b><span>Exhaustive by default, statistical on explicit consent.</span></Link>
      <Link href="/docs/mcp"><b>Connect an agent over MCP →</b><span>Tools filtered by the key's role.</span></Link>
    </div>
  </article>;
}
