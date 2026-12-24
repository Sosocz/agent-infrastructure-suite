import type { Metadata } from "next";
import Link from "next/link";

import { VERIFY_EXAMPLES } from "@/lib/verify-examples.ts";

import { CodeTabs, Composer } from "../landing-client.tsx";
import "../landing.css";
import { PageHead } from "../site.tsx";
import { demoEnabled } from "@/lib/demo.ts";

export const metadata: Metadata = { title: "Sample missions" };

export const dynamic = "force-dynamic";

export default function Missions() {
  return <section>
    <PageHead eyebrow="Missions" title="Run a sample mission."
      lead="Three fixed examples on the live API, with synthetic data. In Verify, one key commits the criteria and another records the proofs: one proof is not enough, two are." />
    <div className="ail-embed"><Composer enabled={demoEnabled()} /></div>
    <h2 style={{ marginTop: 48 }}>The same Verify mission in your code</h2>
    <p className="muted">Complete programs. They need a manager key and an observer key created by two different members.</p>
    <div className="ail-embed ail-framed"><CodeTabs tabs={VERIFY_EXAMPLES} /></div>
    <p style={{ marginTop: 24 }}><Link href="/signup">Create an organization</Link> to run your own, or read the <Link href="/docs/quickstart">quickstart</Link>.</p>
  </section>;
}
