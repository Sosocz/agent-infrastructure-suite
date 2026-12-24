import Link from "next/link";
import { Playground } from "./playground.tsx";
import { VerifyMission } from "./verify.tsx";

export default function PlaygroundPage() {
  return <section><header className="page-head"><p className="eyebrow">Playground</p><h1>Give the engines a real request.</h1>
    <p className="lead">Inspect declared evidence origins or schedule an agent workflow using your own scoped key. Inputs below are editable synthetic examples.</p>
    <p>The portal forwards the key to its configured AIS API for this request. <Link href="/app/keys">Create a key</Link> · <Link href="/docs/reference">API reference</Link> · <Link href="/app/billing">Usage</Link></p>
    <p><Link href="/missions">Run a synthetic mission in the isolated demo workspace →</Link></p>
    </header><Playground />
    <h2 style={{ marginTop: 32 }}>Verify: a complete mission with your keys</h2>
    <VerifyMission />
    <div className="panel"><h2>Try the recovery workflow locally</h2>
      <p>The source distribution includes a complete booking demonstration. Separate scripted agent, observer and provider processes coordinate through AIS. The simulated provider crashes after committing the effect. AIS preserves the unknown operation, blocks a resend and reconciles the signed receipt.</p>
      <pre className="json" tabIndex={0}>python -m demos.recover_booking --migrate</pre>
      <p>Run it from the server distribution with the client SDK on PYTHONPATH and TEST_DATABASE_URL pointing to a dedicated loopback PostgreSQL database ending in _test. Temporary keys are revoked on exit. The processes share a test OS account.</p>
    </div>
  </section>;
}

