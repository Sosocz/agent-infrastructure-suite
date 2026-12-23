import type { Metadata } from "next";
import Link from "next/link";

import { catalogue } from "@/lib/lab/catalogue.ts";
import { PageHead } from "../../site.tsx";

export const metadata: Metadata = { title: "Reproduce" };

type Costs = { computer: string; runs: number; python_start_alone_seconds: number; engines: Record<string, { seconds: number; memory_mb: number; lines_of_code: number }> };

export default async function Reproduce() {
  const { pages, results } = await catalogue(), costs = results.s3_costs ? JSON.parse(results.s3_costs.text) as Costs : undefined;
  const used = (p: (typeof pages)[number]) => [...new Set([...p.findings.flatMap(f => f.values.map(v => v.result)), ...p.figures.map(f => f.result)])].filter(r => Object.hasOwn(results, r));
  return <><PageHead eyebrow="Reproduce" title="Run it yourself." lead="Every number of the lab comes from a script and a result file. The engines use Python alone: no package, no network, no graphics card." />
    <div className="table-wrap"><table><thead><tr><th>Experiment</th><th>Guarantee</th><th>Contract</th>{costs ? <><th>Time</th><th>Memory</th><th>Code</th></> : null}<th>Scripts</th><th>Results</th></tr></thead><tbody>
      {pages.map(p => { const c = costs && Object.hasOwn(costs.engines, p.id) ? costs.engines[p.id] : undefined; return <tr key={p.id}>
        <td><Link href={`/lab/${p.id}`}>{p.title}</Link></td>
        <td>{p.engine?.guarantee ?? "none, a measurement"}</td>
        <td>{p.engine ? `format ${p.lab}, engine ${p.engine.version}` : "–"}</td>
        {costs ? <><td>{c ? `${Math.round(c.seconds * 1000)} ms` : "–"}</td><td>{c ? `${Math.round(c.memory_mb)} MB` : "–"}</td><td>{c ? `${c.lines_of_code} lines` : "–"}</td></> : null}
        <td>{p.bench.map(b => <div key={b}><code>{b}</code></div>)}</td>
        <td>{used(p).map(r => <div key={r}><a href={`/lab/data/${r}`}>{r}</a></div>)}</td></tr>; })}
    </tbody></table></div>
    {costs ? <p className="muted">Median of {costs.runs} runs on the slowest example, in a separate process as in the lab, on {costs.computer}. Starting Python alone takes {Math.round(costs.python_start_alone_seconds * 1000)} ms.</p> : null}
    <h2>How</h2>
    <ol className="steps"><li>Open the folder <code>research/next</code> of the repository with Python 3.13.</li>
      <li>Run a script of the table, for instance <code>python bench_referee.py</code>. The seed is fixed: the result file must not change.</li>
      <li>Results on a local model also need its recorded answers, kept in <code>research/next/data</code>. Collecting them again needs the model and a graphics card, and small differences are possible.</li></ol>
  </>;
}
