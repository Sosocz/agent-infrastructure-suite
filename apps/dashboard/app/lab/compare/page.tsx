import type { Metadata } from "next";
import Link from "next/link";

import { catalogue } from "@/lib/lab/catalogue.ts";
import { rows, sentence } from "@/lib/lab/view.ts";
import { PageHead } from "../../site.tsx";
import { Chart } from "../chart.tsx";

export const metadata: Metadata = { title: "Compare" };

export default async function Compare({ searchParams }: { searchParams: Promise<{ a?: string; b?: string }> }) {
  const [{ pages, results }, { a, b }] = await Promise.all([catalogue(), searchParams]);
  const measured = pages.filter(p => p.findings.length), get = (id: string | undefined, other: number) => measured.find(p => p.id === id) ?? measured[other];
  const left = get(a, 0), right = get(b, a === measured[1]?.id ? 0 : 1);
  if (!left || !right) return <PageHead eyebrow="Compare" title="Two experiments, side by side." lead="Fewer than two experiments have measured results yet, so there is nothing to compare." />;
  return <><PageHead eyebrow="Compare" title="Two experiments, side by side." lead="Results and failures next to each other. Numbers from different experiments answer different questions: they are not a ranking." />
    <form className="compare-form" method="get">
      {([["a", "First", left], ["b", "Second", right]] as const).map(([name, label, now]) => <label key={name}>{label}
        <select name={name} defaultValue={now.id} key={now.id}>{measured.map(p => <option key={p.id} value={p.id}>{p.title}</option>)}</select></label>)}
      <button type="submit">Compare</button>
    </form>
    <div className="compare">{[left, right].map((p, i) => <section key={i}>
      <h2><Link href={`/lab/${p.id}`}>{p.question}</Link></h2>
      {p.findings.map(f => <p key={f.text} className={f.kind === "negative" ? "muted" : undefined}><b>{f.kind === "negative" ? "Did not work. " : "Found. "}</b>{sentence(f, results)}</p>)}
      {p.figures.map(f => <Chart key={f.title} title={f.title} note={f.note} evidence={f.evidence} kind={f.kind} columns={f.columns} rows={rows(f, results)} target={f.target} x={f.x?.label} />)}
      <p className="muted"><b>Guarantee.</b> {p.engine?.guarantee ?? "none, a measurement only"}</p>
    </section>)}</div></>;
}
