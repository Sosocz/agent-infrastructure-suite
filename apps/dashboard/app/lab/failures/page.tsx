import type { Metadata } from "next";
import Link from "next/link";

import { catalogue } from "@/lib/lab/catalogue.ts";
import { sentence } from "@/lib/lab/view.ts";
import { PageHead } from "../../site.tsx";

export const metadata: Metadata = { title: "What failed" };

export default async function Failures() {
  const { pages, results } = await catalogue(), lost = pages.map(p => ({ p, found: p.findings.filter(f => f.kind === "negative") })).filter(x => x.found.length);
  return <><PageHead eyebrow="Negative results" title="What did not work." lead="Missed criteria, methods beaten by simpler ones, costs that were too high. Each line comes from the same files as the good results." />
    <ul className="lab-list">{lost.map(({ p, found }) => <li key={p.id}><Link href={`/lab/${p.id}`}>
      <div><h2>{p.title}</h2><p className="muted">{p.question}</p></div>
      <div className="failed">{found.map(f => <p key={f.text}>{sentence(f, results)}</p>)}</div></Link></li>)}</ul>
  </>;
}
