import type { Metadata } from "next";
import Link from "next/link";

import { catalogue } from "@/lib/lab/catalogue.ts";
import { STATES } from "@/lib/lab/view.ts";
import { PageHead } from "../../site.tsx";

export const metadata: Metadata = { title: "Open questions" };

export default async function Open() {
  const { hypotheses, pages } = await catalogue();
  return <><PageHead eyebrow="Open questions" title="What we do not know yet." lead="None of these statements is a result. Each one comes with the reason it is still open and the test that would prove it wrong." />
    <ol className="open-list">{hypotheses.map(h => { const page = pages.find(p => p.id === h.page); return <li key={h.id} id={h.id}>
      <h2>{h.claim}</h2>
      <p><span className={`badge ${(STATES[h.state] ?? { tone: "neutral" }).tone}`}>{(STATES[h.state] ?? { label: h.state }).label}</span>{page ? <> <Link href={`/lab/${page.id}`}>See {page.title}</Link></> : null}</p>
      <dl><div><dt>Why it is open</dt><dd>{h.why}</dd></div><div><dt>What would refute it</dt><dd>{h.test}</dd></div>
        <div><dt>Read</dt><dd>{h.sources.map(([name, url], i) => <span key={url}>{i ? ", " : null}<a href={url} rel="noreferrer">{name}</a></span>)}</dd></div></dl>
    </li>; })}</ol>
  </>;
}
