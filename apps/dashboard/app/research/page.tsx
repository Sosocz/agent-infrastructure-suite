import type { Metadata } from "next";
import Link from "next/link";

import { CONCEPTS, SCALE } from "@/lib/concepts.ts";

import { Levels, PageHead } from "../site.tsx";

export const metadata: Metadata = { title: "Research & concepts" };

const STATE: Record<string, string> = { "complete": "ok", "experimental": "info", "partial": "warn" };

export default function Research() {
  const by = (n: number) => CONCEPTS.filter(c => c.niveau === n).length;
  const levels = [...new Set(CONCEPTS.map(c => c.niveau))].sort((a, b) => b - a);
  return <section>
    <PageHead eyebrow="Research" title={<>{CONCEPTS.length} concepts, rated in the open.</>}
      lead="Each concept that AIS products build on is placed on a public maturity scale, with the tests that back it, the limit that still applies and what remains to be done. Nothing here is claimed beyond its level." />
    <div className="stat-strip" style={{ border: "1px solid var(--line)", borderRadius: 12, marginBottom: 32 }}>
      {levels.slice(0, 3).map(n => <div key={n}><b>{by(n)}</b><span>level {n} · {SCALE[String(n) as keyof typeof SCALE]}</span></div>)}
      <div><b>{CONCEPTS.length}</b><span>concepts in total</span></div>
    </div>
    <p style={{ marginBottom: 28 }}>These concepts belong to the products. New engines are tested apart, in the <Link href="/lab">Lab</Link>, with <Link href="/lab/failures">what failed</Link> and <Link href="/lab/open">what is still open</Link>.</p>
    <details className="panel" style={{ marginBottom: 28 }}><summary>Maturity scale (0 to 8)</summary>
      <ol start={0} className="steps">{Object.entries(SCALE).map(([k, v]) => <li key={k}><b>{k}</b> — {v}</li>)}</ol>
      <p className="muted small">Levels 6 to 8 require security, performance and resilience qualification, representative external missions and commercial readiness. No concept claims them yet.</p>
    </details>
    <ul className="concept-list">{CONCEPTS.map(c => <li key={c.id}><details>
      <summary><span className="cid">{c.id}</span><span><b style={{ fontWeight: 550 }}>{c.nom}</b> <span className="muted small">· {c.produits.join(", ")}</span></span>
        <Levels value={c.niveau} /><span className={`badge ${STATE[c.état] ?? "neutral"}`}>level {c.niveau}</span></summary>
      <div className="body">
        <p><b style={{ color: "var(--text)" }}>Current limit.</b> {c.limite}</p>
        <p><b style={{ color: "var(--text)" }}>Remaining work.</b> {c.reste}</p>
      </div>
    </details></li>)}</ul>
    <p className="muted small" style={{ marginTop: 20 }}>Source: the T98 matrix in the repository (<code>research/program/matrix-t98.json</code>). Names and notes are translated from French; levels are unchanged.</p>
  </section>;
}
