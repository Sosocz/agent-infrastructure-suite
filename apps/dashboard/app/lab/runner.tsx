"use client";

import { useEffect, useRef, useState, useTransition } from "react";

import { at, named, put, show, type Column, type Control, type Json, type Page } from "@/lib/lab/view.ts";
import { runAll } from "./actions.ts";
import { Chart } from "./chart.tsx";

const ERRORS: Record<string, string> = { brick_failed: "The engine refused this input. Check the values.", busy: "Two runs are already in progress. Try again.", timeout: "The engine was stopped: too long." };

export function Runner({ page, live }: { page: Page; live: boolean }) {
  const [example, setExample] = useState(0), [payload, setPayload] = useState(page.examples![0]!.payload);
  const [out, setOut] = useState<{ result: Json; receipt: Record<string, string>; sweep: Json[] } | null>(null), [error, setError] = useState<string | null>(null);
  const [busy, start] = useTransition(), turn = useRef(0);

  useEffect(() => {
    if (!live) return;
    const mine = ++turn.current, wait = setTimeout(() => start(async () => {
      const asked = [payload, ...(page.sweep?.values.map(v => put(payload, page.sweep!.at, v)) ?? [])];
      let answers: Awaited<ReturnType<typeof runAll>>;
      try { answers = await runAll(page.id, asked); }
      catch { if (mine === turn.current) setError("The laboratory engines did not answer."); return; }
      if (mine !== turn.current) return;
      const first = answers[0], failed = answers.find(a => "error" in a);
      if (!first || "error" in first) { setError(failed && "error" in failed ? ERRORS[failed.error] ?? named(failed.error) : "No answer."); return; }
      setError(null); setOut({ ...first, sweep: answers.slice(1).flatMap(a => "result" in a ? [a.result] : []) });
    }), 350);
    return () => clearTimeout(wait);
  }, [payload, live, page]);

  const sweep = page.sweep, trace = page.trace;
  return <div className="runner">
    <div className="inputs">
      <label>Example<select value={example} onChange={e => { const i = Number(e.target.value); setExample(i); setPayload(page.examples![i]!.payload); }}>
        {page.examples!.map((e, i) => <option key={e.name} value={i}>{e.name}</option>)}</select></label>
      {page.form?.map(c => <Field key={`${example}${c.at}`} control={c} value={at(payload, c.at) as Json} change={v => setPayload(now => put(now, c.at, v))} />)}
    </div>
    <div className="outputs" aria-busy={busy}>
      {!live ? <p className="offline">Engines are offline. Start <code>python research/next/serve.py</code>, set <code>AIS_LAB_URL=http://127.0.0.1:8095</code> for the portal, then reload.</p> : null}
      {error ? <p className="alert" role="alert">{error}</p> : null}
      {out ? <div className={error ? "old" : undefined}>
        <dl>{page.show?.filter(c => c.as !== "table").map(c => <div key={c.at}><dt>{c.label}</dt><dd>{show(at(out.result, c.at), c.as)}</dd></div>)}</dl>
        {page.show?.filter(c => c.as === "table").map(c => <Table key={c.at} column={c} value={at(out.result, c.at)} />)}
        {sweep && out.sweep.length ? <Chart title={`By ${sweep.label.toLowerCase()}`} kind="line" columns={sweep.lines} x={sweep.label}
          rows={out.sweep.map((r, i) => ({ name: String(sweep.values[i]), cells: sweep.lines.map(l => at(r, l.at) as number) }))} /> : null}
        {trace ? <Chart title={trace.label} kind="line" columns={[{ label: "Evidence", at: "", as: "num" }]} x="Step" threshold={trace.threshold}
          rows={(at(out.result, trace.at) as number[]).map((v, i) => ({ name: String(i + 1), cells: [v] }))} /> : null}
        <p className="note">Computed on your input by the Python engine. Not a measurement.</p>
        <details><summary>Full answer and receipt</summary><pre className="json" tabIndex={0}>{JSON.stringify({ result: out.result, receipt: out.receipt }, null, 1)}</pre></details>
      </div> : live && !error ? <p className="muted">Running…</p> : null}
    </div>
  </div>;
}

function Table({ column, value }: { column: Column; value: unknown }) {
  const list: Record<string, unknown>[] = Array.isArray(value) ? value : value && typeof value === "object" ? Object.entries(value).map(([part, v]) => ({ part: named(part), ...(v && typeof v === "object" && !Array.isArray(v) ? v : { value: v }) })) : [];
  const keys = list[0] ? Object.keys(list[0]) : [];
  return <div><h3>{column.label}</h3>{list.length ? <div className="table-wrap"><table><thead><tr>{keys.map(k => <th key={k}>{named(k)}</th>)}</tr></thead>
    <tbody>{list.map((r, i) => <tr key={i}>{keys.map(k => <td key={k}>{show(r[k], "num")}</td>)}</tr>)}</tbody></table></div> : <p className="muted">None</p>}</div>;
}

function Field({ control: c, value, change }: { control: Control; value: Json; change: (v: Json) => void }) {
  const [text, setText] = useState(() => c.control === "json" ? JSON.stringify(value) : ""), [bad, setBad] = useState(false);
  if (c.control === "slider") return <label><span>{c.label}<b>{String(value)}</b></span>
    <input type="range" min={c.min} max={c.max} step={c.step} value={Number(value)} onChange={e => change(Number(e.target.value))} /></label>;
  if (c.control === "choice") return <label>{c.label}<select value={String(value)} onChange={e => change(e.target.value)}>{c.options.map(o => <option key={o} value={o}>{named(o)}</option>)}</select></label>;
  if (c.control === "toggle") return <label className="toggle"><input type="checkbox" checked={Boolean(value)} onChange={e => change(e.target.checked)} />{c.label}</label>;
  return <label>{c.label}<textarea rows={3} spellCheck={false} value={text} aria-invalid={bad} onChange={e => {
    setText(e.target.value);
    try { change(JSON.parse(e.target.value) as Json); setBad(false); } catch { setBad(true); }
  }} />{bad ? <span className="bad-json">Not valid JSON yet. The last valid value is used.</span> : null}</label>;
}
