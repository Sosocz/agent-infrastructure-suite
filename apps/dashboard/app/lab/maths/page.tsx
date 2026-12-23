import type { Metadata } from "next";
import Link from "next/link";

import { catalogue } from "@/lib/lab/catalogue.ts";
import { EQUATIONS } from "@/lib/lab/math.ts";
import { PageHead } from "../../site.tsx";
import { Maths } from "../maths.tsx";

export const metadata: Metadata = { title: "Mathematics" };

export default async function MathsPage() {
  const { pages } = await catalogue();
  return <><PageHead eyebrow="Mathematics" title="The statement behind each engine." lead="What is promised, and under which conditions. Most of these results are older than AIS; each page names its sources." />
    <div className="maths">{pages.map(p => <section key={p.id}>
      <h2><Link href={`/lab/${p.id}`}>{p.title}</Link></h2>
      <Maths equations={EQUATIONS[p.id]} text={p.equation} />
      <p className="muted">{p.engine ? `${p.engine.guarantee}.` : "Measurement only, no guarantee."} {p.limits[0]}</p>
    </section>)}</div></>;
}
