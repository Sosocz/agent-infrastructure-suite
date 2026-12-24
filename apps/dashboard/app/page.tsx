/*
 * AIS home page. Visual language inspired by the firecrawl.dev home page;
 * code and copy are AIS's own. Figures come from the live API or the repository.
 */
import Link from "next/link";

import { CATALOG } from "@/lib/catalog.ts";
import { CONCEPTS, SCALE } from "@/lib/concepts.ts";
import { FAQ, MCP } from "@/lib/home-content.ts";
import { openapi, operations } from "@/lib/openapi.ts";
import { VERIFY_EXAMPLES } from "@/lib/verify-examples.ts";

import { FcBackground, FcColumnRules } from "./fc-background.tsx";
import { CodeTabs, Composer, UseCases, type UseCase } from "./landing-client.tsx";
import "./landing.css";
import { demoEnabled } from "@/lib/demo.ts";

export const dynamic = "force-dynamic";

const TOTAL = 9;
const PRODUCTS = CATALOG.filter(e => e.category === "Products");
const MODULES = CATALOG.filter(e => e.category !== "Products");
const product = (id: string) => CATALOG.find(e => e.id === id)!;

const CASES: UseCase[] = [
  { id: "verify", title: "Verify a delivery", text: "Commit criteria first, let a separate observer record proof, get a signed decision.",
    href: "/products/verify", limit: product("verify").limit,
    steps: [["Criteria", "POST /v1/verify/prepare"], ["Evidence", "POST /v1/verify/observe"], ["Status", "GET /v1/verify/{id}/status"],
      ["Decision", "POST /v1/verify/{id}/finalize"], ["Certificate", "POST /v1/verify/{id}/certificate"]] },
  { id: "audit", title: "Audit a batch", text: "Check every critical item and a committed sample of the rest, with an explicit risk limit.",
    href: "/products/audit", limit: product("audit").limit,
    steps: [["Population", "POST /v1/audit/prepare"], ["Evidence", "POST /v1/audit/observe"], ["Recheck", "POST /v1/audit/recheck"]] },
  { id: "transfer", title: "Hand off a mission", text: "Give the next agent a manifest it can trust: goal, dependencies, finished work, artifact digests.",
    href: "/products/transfer", limit: product("transfer").limit,
    steps: [["Export", "POST /v1/transfers/export"], ["Import", "POST /v1/transfers/import"], ["Revalidate", "POST /v1/transfers/{id}/revalidate"]] },
  { id: "topology", title: "Coordinate a team", text: "Plan who does what within a budget and a deadline, then reserve shared resources safely.",
    href: "/products/topology", limit: product("topology").limit,
    steps: [["Plan", "POST /v1/topology/solve"], ["Origins", "POST /v1/independence/analyze"], ["Coordinate", "Agent Sync tasks, messages, reservations"]] },
];

const GUARANTEES: [string, string, string][] = [
  ["Separated roles", "Producer, observer and manager hold different keys.", "Verify refuses an observer created by the manager's own member."],
  ["Unknown is a result", "Missing evidence yields unknown, never a silent accept.", "Solvers report optimal, feasible or unknown."],
  ["Replayable", "Closed missions are sealed.", "Replaying the recorded events must reproduce the decision."],
  ["Signed certificates", "Decisions export as signed certificates.", "Any change breaks the signature, and a revoked certificate stops being current."],
  ["Tenant isolation", "Row-level security per organization.", "On top of application authorization on every call."],
  ["Idempotent retries", "Same request_id, same input, same result.", "A timeout never creates a second effect."],
];

function SectionHead({ n, label }: { n: number; label: string }) {
  return <div className="ail-sechead"><span className="ail-mono"><b>[ {String(n).padStart(2, "0")}</b> / {String(TOTAL).padStart(2, "0")} ]</span>
    <span className="ail-mono">·</span><span className="ail-mono">{label}</span></div>;
}

function Title({ pill, children, sub }: { pill: string; children: React.ReactNode; sub?: string }) {
  return <div className="ail-title">
    <span className="ail-pill"><i aria-hidden="true" />{pill}</span>
    <h2>{children}</h2>
    {sub ? <p>{sub}</p> : null}
  </div>;
}

export default async function Landing() {
  const ops = operations(await openapi()).length;
  const byLevel = (n: number) => CONCEPTS.filter(c => c.niveau === n).length;
  return <div className="ail">
    <FcColumnRules />
    {/* Hero */}
    <section className="ail-hero">
      <FcBackground hero />
      <div className="ail-hero-inner">
        <Link href="/research" className="ail-announce">{CONCEPTS.length} research concepts, each with its limits <span aria-hidden="true">›</span></Link>
        <h1>Infrastructure for<br />verifiable <em>agent work</em></h1>
        <p className="ail-lead">Define mission criteria, check evidence, coordinate agents and reuse validated work through one API or MCP server. <mark>Self-hostable.</mark></p>
        <div className="ail-ctas">
          <Link href="/missions" className="ail-btn primary">Try a sample mission</Link>
          <Link href="/docs" className="ail-btn ghost">Read the docs</Link>
        </div>
      </div>
      <div className="ail-hero-demo"><Composer enabled={demoEnabled()} /></div>
    </section>

    {/* Interfaces strip */}
    <section className="ail-strip">
      <p>Built on <b>open interfaces</b><br />your agents already speak</p>
      {["REST API", "Python SDK", "TypeScript SDK", "MCP server", ops ? `${ops} OpenAPI operations` : "OpenAPI", "PostgreSQL 17"].map(t => <span key={t}>{t}</span>)}
    </section>

    <SectionHead n={1} label="USE CASES" />
    <section className="ail-sec">
      <Title pill="Use cases" sub="Their output only shows part of the picture. AIS checks the rest before you rely on it.">Agents deliver <em>real work</em> now</Title>
      <UseCases cases={CASES} />
    </section>

    <SectionHead n={2} label="DEVELOPERS" />
    <section className="ail-sec">
      <Title pill="One mission, four interfaces" sub="The same Verify mission in REST, Python, TypeScript and MCP: one proof, status pending; the second proof, accept and a signed certificate.">Verify, audit and <em>replay any run</em></Title>
      <div className="ail-cells three">
        {PRODUCTS.map(p => <Link key={p.id} href={`/products/${p.id}`} className="ail-cell center">
          <span className="ail-icon" aria-hidden="true">{p.short}</span><h3>{p.name.replace("Agent ", "")}</h3><p>{p.question}</p>
          <span className="ail-more">Learn more ›</span></Link>)}
      </div>
      <CodeTabs tabs={VERIFY_EXAMPLES} />
    </section>

    <SectionHead n={3} label="CATALOG" />
    <section className="ail-heat">
      <span className="ail-pill light"><i aria-hidden="true" />AIS catalog</span>
      <h2>{PRODUCTS.length} products and<br />{MODULES.length} more modules</h2>
      <p>Each key names the products it may call. Missions and records share the same organization, quotas and metering.</p>
      <div className="ail-chips">{[...PRODUCTS, ...MODULES].map(e => <Link key={e.id} href={`/products/${e.id}`}>{e.name.replace("Agent ", "")}</Link>)}</div>
      <Link href="/products" className="ail-btn white">Browse the catalog ›</Link>
    </section>

    <SectionHead n={4} label="ONE INSTALL" />
    <section className="ail-sec">
      <div className="ail-split">
        <span className="ail-pill"><i aria-hidden="true" />Agent ready</span>
        <div>
          <h2 className="ail-h2-left">Connect once.<br /><em>Your agent sees only what its key allows.</em></h2>
          <p className="ail-p">The stdio MCP server lists tools from the key&apos;s role and product grants. An agent key reports work; it can never record proofs or close the mission.</p>
        </div>
      </div>
      <div className="ail-cells two">
        <div className="ail-cell"><p className="ail-lede"><b>One config.</b> Point any MCP client at AIS with an agent key.</p>
          <CodeTabs tabs={[{ label: "mcp.json", code: MCP }]} /><Link href="/docs/mcp" className="ail-more">View the MCP guide ›</Link></div>
        <div className="ail-cell"><p className="ail-lede"><b>Agent onboarding.</b> Are you an agent? Read the OpenAPI document the API publishes itself.</p>
          <CodeTabs tabs={[{ label: "cURL", code: 'curl -s "$AIS_API_URL/openapi.json"' }]} /><Link href="/docs/reference" className="ail-more">View the reference ›</Link></div>
      </div>
    </section>

    <SectionHead n={5} label="BUILT FOR PROOF" />
    <section className="ail-sec">
      <Title pill="Built for proof" sub="Every answer says what it does not prove. Read the limit before you rely on the decision.">Signed, replayable and <em>honest about limits</em></Title>
      <div className="ail-cells two">
        <div className="ail-cell"><p className="ail-lede"><b>Three outcomes, not two.</b> Accept, reject or unknown: missing evidence never turns into a silent accept.</p>
          <div className="ail-bars"><span className="ok">accept</span><span className="bad">reject</span><span className="unk">unknown</span></div></div>
        <div className="ail-cell"><p className="ail-lede"><b>Live API surface.</b> {ops ? `${ops} operations are published right now by the API's own OpenAPI document.` : "The API publishes its own OpenAPI document."}</p>
          <Link href="/docs/reference" className="ail-more">Browse operations ›</Link></div>
      </div>
    </section>

    <SectionHead n={6} label="GUARANTEES" />
    <section className="ail-sec">
      <Title pill="By construction" sub="Enforced by the server, not by the client.">We handle <em>the hard parts</em></Title>
      <div className="ail-cells three">{GUARANTEES.map(([k, a, b]) => <div key={k} className="ail-cell">
        <span className="ail-kicker">{k}</span><p className="ail-lede"><b>{a}</b> {b}</p></div>)}</div>
    </section>

    <SectionHead n={7} label="RESEARCH" />
    <section className="ail-sec">
      <div className="ail-split">
        <span className="ail-pill"><i aria-hidden="true" />Research</span>
        <div><h2 className="ail-h2-left">{CONCEPTS.length} concepts tracked<br />with their <em>proofs and limits</em></h2>
          <p className="ail-p">{byLevel(5)} at reproducible experimental validation, {byLevel(4)} integrated in AIS, {CONCEPTS.length - byLevel(5) - byLevel(4)} earlier. None is sold as ready before it is.</p></div>
      </div>
      <div className="ail-marquee"><div className="ail-track">
        {[...CONCEPTS, ...CONCEPTS].map((c, i) => <article key={`${c.id}-${i}`} className="ail-concept" aria-hidden={i >= CONCEPTS.length}>
          <header><span className="ail-mono">#{c.id}</span><span className={`ail-state s${c.niveau}`}>level {c.niveau} · {SCALE[String(c.niveau) as keyof typeof SCALE]}</span></header>
          <h3>{c.nom}</h3><p>{c.limite}</p></article>)}
      </div></div>
      <div className="ail-center"><Link href="/research" className="ail-btn ghost">See the full matrix</Link></div>
    </section>

    <SectionHead n={8} label="SELF-HOST" />
    <section className="ail-sec">
      <Title pill="Run it yourself" sub="FastAPI on PostgreSQL 17. Migrations, signing keys and a local payment simulator for tests.">Built to run <em>on your own servers</em></Title>
      <div className="ail-repo">
        <div className="ail-repo-head"><b>agent-infrastructure-suite</b><span className="ail-tag">Self-hosted</span></div>
        {[["backend/", "FastAPI service, metering, row-level security"], ["sdk/python", "ais_client, with the stdio MCP server"], ["sdk/typescript", "@ais/sdk for Node 24+, server-side"], ["apps/dashboard", "This portal: docs, playground, console"]]
          .map(([a, b]) => <div key={a} className="ail-repo-row"><span className="ail-mono">{a}</span><span>{b}</span></div>)}
      </div>
      <div className="ail-center"><Link href="/docs/self-hosting" className="ail-btn ghost">Self-hosting guide ›</Link></div>
    </section>

    <section className="ail-cta">
      <FcBackground labels={["[ PREPARE ]", "[ OBSERVE ]", "[ FINALIZE ]", "[ REPLAY ]"]} />
      <div className="ail-cta-inner">
        <span className="ail-pill"><i aria-hidden="true" />Get started</span>
        <h2>Ready to build?</h2>
        <p>Create an organization, issue scoped keys and run your first verified mission.</p>
        <div className="ail-ctas"><Link href="/signup" className="ail-btn primary">Create an account</Link><Link href="/pricing" className="ail-btn ghost">See our plans</Link></div>
        <Link href="/docs/mcp" className="ail-more">Are you an AI agent? See MCP setup ›</Link>
      </div>
    </section>

    <SectionHead n={9} label="FAQ" />
    <section className="ail-sec">
      <div className="ail-split">
        <span className="ail-pill"><i aria-hidden="true" />FAQ</span>
        <div><h2 className="ail-h2-left">Frequently<br />asked <em>questions</em></h2><p className="ail-p">Everything you need to know about AIS.</p></div>
      </div>
      <div className="ail-faq"><h3>General</h3><div>{FAQ.map(([q, a]) => <details key={q}><summary>{q}</summary><p>{a}</p></details>)}</div></div>
    </section>
  </div>;
}
