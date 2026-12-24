import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { catalogue } from "@/lib/lab/catalogue.ts";
import { EQUATIONS } from "@/lib/lab/math.ts";
import { ACCESS, rows, sentence, stage, standing } from "@/lib/lab/view.ts";
import { Chart } from "../chart.tsx";
import { Maths } from "../maths.tsx";
import { Runner } from "../runner.tsx";
import { WIDGETS } from "../widgets.tsx";

type Props = { params: Promise<{ id: string }> };

const find = async ({ params }: Props) => { const { id } = await params, c = await catalogue(); return { ...c, page: c.pages.find(p => p.id === id) }; };

export async function generateMetadata(props: Props): Promise<Metadata> {
  const { page } = await find(props);
  return { title: page?.title ?? "Unknown experiment", description: page?.summary };
}

export default async function Experiment(props: Props) {
  const { page: p, results, live } = await find(props);
  if (!p) notFound();
  const Widget = WIDGETS[p.id];
  return <article className="lab-page">
    <header className="page-head"><p className="eyebrow">{p.title}</p><h1>{p.question}</h1><p className="lead">{p.summary}</p>
      <p className="stage"><strong>{stage(p).label}.</strong> {stage(p).means}</p>
      {p.access && ACCESS[p.access] ? <p className="stage"><strong>{ACCESS[p.access].label}.</strong> {ACCESS[p.access].means}</p> : null}</header>
    {p.findings.length ? <div className="findings">{p.findings.map(f => <section key={f.text} className={f.kind}>
      <h2>{f.kind === "result" ? "What was found" : "What did not work"}</h2><p>{sentence(f, results)}</p>
      {standing(f) ? <p className="standing">{standing(f)}</p> : null}
    </section>)}</div> : <div className="alert info">Not measured yet. The engine can be tried below.</div>}
    {p.figures.length ? <section><h2>Measurements</h2><div className="figures">{p.figures.map(f =>
      <Chart key={f.title} title={f.title} note={f.note} evidence={f.evidence} kind={f.kind} columns={f.columns} rows={rows(f, results)} target={f.target} x={f.x?.label} />)}</div></section> : null}
    {Widget ? <section><h2>Try it here</h2><Widget /></section> : null}
    {p.engine && p.examples?.length ? <section><h2>Run the engine</h2><Runner page={p} live={live} /></section> : null}
    <section><h2>The mathematics</h2><Maths equations={EQUATIONS[p.id]} text={p.equation} />
      {p.engine ? <p className="muted">Guarantee: {p.engine.guarantee}.</p> : null}</section>
    <div className="split"><section><h2>Limits</h2><ul>{p.limits.map(l => <li key={l}>{l}</li>)}</ul></section>
      <section><h2>Earlier work</h2><ul>{p.prior.map(([name, url]) => <li key={url}><a href={url} rel="noreferrer">{name}</a></li>)}</ul></section></div>
    <section><h2>Reproduce</h2>
      <p>From <code>research/next</code>: {p.bench.map((b, i) => <span key={b}>{i ? ", " : null}<code>{b}</code></span>)}.
        {" "}The engine is experimental and separate from the AIS products. <Link href={`/lab/compare?a=${p.id}`}>Compare with another experiment</Link></p>
      <div className="table-wrap"><table><thead><tr><th>File</th><th>SHA-256</th></tr></thead><tbody>
        {p.engine ? <tr><td>Engine {p.engine.id} {p.engine.version}</td><td><code>{p.code_sha256?.slice(0, 16)}</code></td></tr> : null}
        {p.files.map(f => <tr key={f}><td><a href={`/lab/data/${f}`}>{f}.json</a></td><td><code>{results[f]?.sha256.slice(0, 16)}</code></td></tr>)}
      </tbody></table></div></section>
  </article>;
}
