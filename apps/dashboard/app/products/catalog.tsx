"use client";

import Link from "next/link";
import { useState } from "react";

type Item = { id: string; name: string; short: string; question: string; category: string };

export function Catalog({ entries, categories, text }: { entries: Item[]; categories: string[]; text: Record<string, string> }) {
  const [filter, setFilter] = useState<string>("");
  const [query, setQuery] = useState("");
  const shown = entries.filter(e => (!filter || e.category === filter) &&
    (e.name + " " + e.question).toLowerCase().includes(query.trim().toLowerCase()));
  const groups = (filter ? [filter] : categories).filter(c => shown.some(e => e.category === c));
  return <>
    <div className="row" style={{ justifyContent: "space-between", marginBottom: 8 }}>
      <div className="filters" role="group" aria-label="Category" style={{ margin: 0 }}>
        <button aria-pressed={!filter} onClick={() => setFilter("")}>All</button>
        {categories.map(c => <button key={c} aria-pressed={filter === c} onClick={() => setFilter(c)}>{c}</button>)}
      </div>
      <label className="small muted" style={{ display: "flex", gap: 8, alignItems: "center" }}>Search
        <input type="search" value={query} onChange={e => setQuery(e.target.value)} placeholder="Name or question" /></label>
    </div>
    <p className="muted small" role="status">{shown.length} of {entries.length}</p>
    {groups.map(group => <section key={group} style={{ marginTop: 28 }}>
      <h2>{group}</h2><p className="muted">{text[group]}</p>
      <div className="cells" style={{ border: "1px solid var(--line)", borderRadius: 12, overflow: "hidden", borderBottom: 0 }}>
        {shown.filter(e => e.category === group).map(e => <Link key={e.id} href={`/products/${e.id}`} className="cell">
          <span className="icon" aria-hidden="true">{e.short}</span><h3>{e.name}</h3><p>{e.question}</p><span className="go">Details →</span>
        </Link>)}
      </div>
    </section>)}
    {!shown.length ? <p className="alert neutral">No product matches this search.</p> : null}
  </>;
}
