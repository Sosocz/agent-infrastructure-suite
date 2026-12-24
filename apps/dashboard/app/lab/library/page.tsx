import type { Metadata } from "next";
import Link from "next/link";

import { catalogue } from "@/lib/lab/catalogue.ts";
import { PageHead } from "../../site.tsx";

export const metadata: Metadata = { title: "Publications" };

export default async function Library() {
  const { pages, registry } = await catalogue(), works = new Map<string, { name: string; used: typeof pages }>();
  for (const p of pages) for (const [name, url] of p.prior) works.set(url, { name, used: [...(works.get(url)?.used ?? []), p] });
  return <><PageHead eyebrow="Publications" title="What we build on." lead="Published work that each experiment compares with or relies on. AIS has not published a paper of its own yet." />
    <div className="table-wrap"><table><thead><tr><th>Work</th><th>Used in</th></tr></thead><tbody>
      {[...works].sort((a, b) => a[1].name.localeCompare(b[1].name)).map(([url, w]) => <tr key={url}><td><a href={url} rel="noreferrer">{w.name}</a></td>
        <td>{w.used.map((p, i) => <span key={p.id}>{i ? ", " : null}<Link href={`/lab/${p.id}`}>{p.title}</Link></span>)}</td></tr>)}
    </tbody></table></div>
    {registry.length ? <section className="registry"><h2>Independent checks</h2>
      <p className="muted">Recorded by another agent of the project, in French, with its own scale.</p>
      <div className="table-wrap"><table lang="fr"><thead><tr><th lang="en">Hypothesis</th><th lang="en">Data</th><th lang="en">State</th><th lang="en">Limit</th></tr></thead><tbody>
        {registry.map(r => <tr key={r.id}><td>{r.hypothese}</td><td>{r.nature.replaceAll("_", " ")}</td><td>{r.maturite.replaceAll("_", " ")}</td><td>{r.limite}</td></tr>)}
      </tbody></table></div></section> : null}
  </>;
}
