"use client";

import { useId, useState, type CSSProperties } from "react";

import { EVIDENCE, show, span, type Column, type Figure, type Kind, type Row } from "@/lib/lab/view.ts";

type Props = { title: string; note?: string; evidence?: Kind; kind: Figure["kind"]; columns: Column[]; rows: Row[]; target?: number; x?: string; threshold?: number };

/** One figure: chart, legend from two series on, and the same numbers as a table. */
export function Chart(props: Props) {
  const { title, note, evidence, kind, columns, rows } = props, [table, setTable] = useState(false);
  const series = kind === "record" ? columns.slice(0, 1) : columns;
  return <figure className="chart">
    <figcaption><h3>{title}</h3>{evidence ? <span className={`badge ${EVIDENCE[evidence].tone}`} title={EVIDENCE[evidence].means}>{EVIDENCE[evidence].label}</span> : null}
      <button type="button" className="small secondary" aria-pressed={table} onClick={() => setTable(!table)}>{table ? "Chart" : "Table"}</button></figcaption>
    {!table && series.length > 1 ? <ul className="legend">{(kind === "interval" ? [{ label: columns[0]!.label.startsWith("Certified") ? "Certified range" : "Interval" }, ...columns.slice(2)] : columns).map((c, i) =>
      <li key={c.label}><i className={`s${i}`} />{c.label}</li>)}</ul> : null}
    {table ? <div className="table-wrap"><table><thead><tr><th>{props.x ?? "Case"}</th>{series.map(c => <th key={c.label} className="num">{c.label}</th>)}</tr></thead>
      <tbody>{rows.map((r, i) => <tr key={i}><td>{r.name}</td>{r.cells.map((v, j) => <td key={j} className="num">{show(v, columns[kind === "record" ? i : j]!.as)}</td>)}</tr>)}</tbody></table></div>
      : kind === "line" ? <Lines {...props} /> : kind === "interval" ? <Intervals {...props} /> : <Bars {...props} />}
    {note ? <p className="note">{note}</p> : null}
  </figure>;
}

const place = (left: number, width?: number) => ({ "--at": `${100 * left}%`, ...(width === undefined ? {} : { "--w": `${100 * width}%` }) }) as CSSProperties;

function Bars({ kind, columns, rows, target }: Props) {
  const shares = columns.every(c => c.as === "pct"), top = Math.max(...rows.flatMap(r => r.cells.map(v => v ?? 0)), target ?? 0, 1e-9);
  const most = shares && top > .5 ? 1 : top;
  return <div className="bars">{rows.map((r, i) => <div className="bar-row" key={i}><span className="bar-name">{r.name}</span>
    <div className="bar-set">{r.cells.map((v, j) => {
      const c = columns[kind === "record" ? i : j]!;
      return <div className="meter" key={j} title={`${r.name}, ${c.label}: ${show(v, c.as)}`}>
        <span className="track">{v ? <i className={`s${kind === "record" ? 0 : j}`} style={place(0, v / most)} /> : null}{target ? <em style={place(target / most)} /> : null}</span>
        <b>{show(v, c.as)}</b></div>;
    })}</div></div>)}{target ? <p className="note">The vertical mark is the promise, {show(target, columns[0]!.as)}.</p> : null}</div>;
}

function Intervals({ columns, rows }: Props) {
  const [from, to] = span(rows.flatMap(r => r.cells)), at = (v: number) => (v - from) / (to - from), as = columns[0]!.as;
  return <div className="bars intervals">{rows.map((r, i) => { const [low, high, ...dots] = r.cells;
    return <div className="bar-row" key={i}><span className="bar-name">{r.name}</span>
      <span className="track" tabIndex={0} role="img" aria-label={columns.map((c, j) => `${c.label}: ${show(r.cells[j], c.as)}`).join(", ")} title={columns.map((c, j) => `${c.label}: ${show(r.cells[j], c.as)}`).join("\n")}>
        <i className="range" style={place(at(low ?? from), at(high ?? to) - at(low ?? from))} />{from < 0 ? <em style={place(at(0))} /> : null}{dots.map((d, j) => d === null ? null : <u key={j} className={`s${j + 1}`} style={place(at(d))} />)}
      </span></div>; })}
    <div className="bar-row axis"><span /><span><span>{show(from, as)}</span><span>{show((from + to) / 2, as)}</span><span>{show(to, as)}</span></span></div>{from < 0 ? <p className="note">The vertical mark is zero: no effect.</p> : null}</div>;
}

const W = 640, H = 240, L = 46, R = 14, T = 12, B = 30;
function Lines({ title, columns, rows, x, threshold }: Props) {
  const [near, setNear] = useState<number | null>(null), id = useId();
  const xs = rows.map(r => Number(r.name)), ys = rows.flatMap(r => r.cells.filter(v => v !== null)), shares = columns.every(c => c.as === "pct");
  const low = Math.min(...xs), high = Math.max(...xs), peak = Math.max(...ys, threshold ?? 0, 1e-9), top = shares && peak > .5 ? 1 : peak * 1.08;
  const px = (v: number) => L + (W - L - R) * (high === low ? .5 : (v - low) / (high - low)), py = (v: number) => T + (H - T - B) * (1 - v / top);
  const pick = (clientX: number, box: DOMRect) => { const v = (clientX - box.left) / box.width * W; setNear(xs.reduce((best, u, i) => Math.abs(px(u) - v) < Math.abs(px(xs[best]!) - v) ? i : best, 0)); };
  const order = xs.map((_, i) => i).sort((a, b) => xs[a]! - xs[b]!), marks = [...new Set([low, xs[order[Math.floor(xs.length / 2)]!]!, high])];
  return <div className="lines"><svg viewBox={`0 0 ${W} ${H}`} role="img" aria-labelledby={id} tabIndex={0} onPointerMove={e => pick(e.clientX, e.currentTarget.getBoundingClientRect())} onPointerLeave={() => setNear(null)}
    onKeyDown={e => { const d = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0; if (d) { e.preventDefault(); const k = near === null ? 0 : order.indexOf(near) + d; setNear(order[Math.max(0, Math.min(order.length - 1, k))]!); } }}>
    <title id={id}>{title}</title>
    {[0, .5, 1].map(f => <g key={f}><line className="grid-line" x1={L} x2={W - R} y1={py(f * top)} y2={py(f * top)} /><text x={L - 6} y={py(f * top) + 4} textAnchor="end">{show(f * top, columns[0]!.as === "pct" ? "pct" : "num")}</text></g>)}
    {marks.map(m => <text key={m} x={px(m)} y={H - 10} textAnchor="middle">{m}</text>)}
    {threshold ? <line className="threshold" x1={L} x2={W - R} y1={py(threshold)} y2={py(threshold)} /> : null}
    {columns.map((c, j) => <path key={c.label} className={`s${j}`} d={order.filter(i => rows[i]!.cells[j] !== null).map((i, n) => `${n ? "L" : "M"}${px(xs[i]!)} ${py(rows[i]!.cells[j]!)}`).join("")} />)}
    {near === null ? null : <><line className="cross" x1={px(xs[near]!)} x2={px(xs[near]!)} y1={T} y2={H - B} />{columns.map((c, j) => { const v = rows[near]!.cells[j]; return v === null || v === undefined ? null : <circle key={c.label} className={`s${j}`} cx={px(xs[near]!)} cy={py(v)} r="4.5" />; })}</>}
  </svg><p className="readout" aria-live="polite">{near === null ? x : <>{x} {rows[near]!.name}: {columns.map((c, j) => `${c.label} ${show(rows[near]!.cells[j], c.as)}`).join(", ")}</>}</p></div>;
}
