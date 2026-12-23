import Link from "next/link";

import { catalogue } from "@/lib/lab/catalogue.ts";
import { EVIDENCE, sentence, stage, type Kind } from "@/lib/lab/view.ts";
import { PageHead } from "../site.tsx";

export default async function Lab({ searchParams }: { searchParams: Promise<{ evidence?: string }> }) {
  const [{ pages, results, skipped, hypotheses }, { evidence }] = await Promise.all([catalogue(), searchParams]);
  const kinds = Object.keys(EVIDENCE) as Kind[], chosen = kinds.find(k => k === evidence);
  const shown = pages.filter(p => !chosen || p.figures.some(f => f.evidence === chosen));
  return <>
    <PageHead eyebrow="AIS Lab" title="Experiments you can take apart."
      lead="Each page states a question, what was measured, what failed, and the engine that produced it. Change the inputs, run it, compare it with the usual methods." />
    <dl className="tiers">
      <div><dt><Link href="/products">Products</Link></dt><dd>Six capabilities with an API, tests and support. Nothing on this page belongs to them.</dd></div>
      <div><dt>Prototypes, {pages.filter(p => p.engine).length}</dt><dd>Engines that run and were measured. They can change or disappear.</dd></div>
      <div><dt><Link href="/lab/open">Open questions, {hypotheses.length}</Link></dt><dd>Ideas that nobody has established, each with the test that would refute it.</dd></div>
    </dl>
    <nav className="chips" aria-label="Filter by evidence">
      <Link href="/lab" scroll={false} aria-current={chosen ? undefined : "true"}>All, {pages.length}</Link>
      {kinds.map(k => <Link key={k} href={`/lab?evidence=${k}`} scroll={false} aria-current={chosen === k ? "true" : undefined}>{EVIDENCE[k].label}</Link>)}
    </nav>
    {chosen ? <p className="muted chips-note">{EVIDENCE[chosen].means}</p> : null}
    <ul className="lab-list">{shown.map(p => {
      const good = p.findings.find(f => f.kind === "result");
      return <li key={p.id}><Link href={`/lab/${p.id}`}>
        <div><h2>{p.question}</h2><p className="muted">{p.title}</p><p className="stage">{stage(p).label}</p></div>
        <div><p>{good ? sentence(good, results) : "Not measured yet. The engine can be tried."}</p>
          <p className="tags">{[...new Set(p.figures.map(f => f.evidence))].map(k => <span key={k} className={`badge ${EVIDENCE[k].tone}`}>{EVIDENCE[k].label}</span>)}</p></div>
      </Link></li>;
    })}</ul>
    {skipped.length ? <div className="alert info">Left out because their page is broken: {skipped.map(s => `${s.id} (${s.why})`).join(", ")}.</div> : null}
  </>;
}
