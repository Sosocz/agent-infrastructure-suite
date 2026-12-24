"use client";

import { useMemo, useState, type ComponentType } from "react";

import { effectMoves, effectStart, selectionWorld, STRATEGIES, type EffectState, type Strategy } from "@/lib/lab/engines.ts";
import { named } from "@/lib/lab/view.ts";
import { Chart } from "./chart.tsx";

/** Optional extras, in the browser, for engines this portal knows. Every other engine works without one. */
export const WIDGETS: Record<string, ComponentType> = { effects: Crash, adaptive_gate: Selection };

function Crash() {
  const [strategy, setStrategy] = useState<Strategy>("lookup"), [stale, setStale] = useState(false), [path, setPath] = useState<[string, EffectState][]>([]);
  const now = path.at(-1)?.[1] ?? effectStart(), moves = effectMoves(now, strategy, stale);
  const reset = () => setPath([]);
  return <div className="runner">
    <div className="inputs"><label>Strategy<select value={strategy} onChange={e => { setStrategy(e.target.value as Strategy); reset(); }}>{STRATEGIES.map(s => <option key={s} value={s}>{named(s)}</option>)}</select></label>
      <label className="toggle"><input type="checkbox" checked={stale} onChange={e => { setStale(e.target.checked); reset(); }} />Reads may be out of date</label>
      <p className="muted">You play the network and the crashes. Try to get the effect applied twice.</p></div>
    <div className="outputs"><dl><div><dt>Effects applied</dt><dd className={now.applied > 1 ? "bad-value" : undefined}>{now.applied}</dd></div><div><dt>The worker believes</dt><dd>{named(now.ledger)}</dd></div></dl>
      {now.applied > 1 ? <p className="alert" role="status">Applied {now.applied} times. This strategy can duplicate.</p> : null}
      <h3>What happens next?</h3>
      <div className="moves">{moves.length ? moves.map(([name, next], i) => <button key={i} type="button" className="secondary small" onClick={() => setPath([...path, [name, next]])}>{named(name)}</button>) : <span className="muted">Nothing more can happen.</span>}</div>
      {path.length ? <><ol className="history">{path.map(([name], i) => <li key={i}>{named(name)}</li>)}</ol>
        <div className="moves"><button type="button" className="secondary small" onClick={() => setPath(path.slice(0, -1))}>Undo</button><button type="button" className="secondary small" onClick={reset}>Start again</button></div></> : null}
    </div></div>;
}

function Selection() {
  const [seed, setSeed] = useState(7), [tasks, setTasks] = useState(100), [share, setShare] = useState(0);
  const [greedy, gate] = useMemo(() => selectionWorld(seed, tasks, 40, .6, .12, share), [seed, tasks, share]);
  return <div className="runner"><div className="inputs">
    <label><span>Tests<b>{tasks}</b></span><input type="range" min={20} max={400} step={20} value={tasks} onChange={e => setTasks(Number(e.target.value))} /></label>
    <label><span>Candidates that are really better<b>{Math.round(share * 100)}%</b></span><input type="range" min={0} max={.5} step={.05} value={share} onChange={e => setShare(Number(e.target.value))} /></label>
    <button type="button" className="secondary" onClick={() => setSeed(seed + 1)}>Draw another world</button>
    <p className="muted">Simulation. 40 candidates are tried on the same tests. Start with none better: every gain shown is luck.</p></div>
    <div className="outputs"><dl><div><dt>False promotions, best score</dt><dd>{greedy!.falsePromotions}</dd></div><div><dt>False promotions, gate</dt><dd>{gate!.falsePromotions}</dd></div></dl>
      <Chart title="Best score wins: announced and true success" evidence="synthetic" kind="line" x="Candidate" columns={[{ label: "Announced", at: "", as: "pct" }, { label: "True", at: "", as: "pct" }]}
        rows={greedy!.claimed.map((c, i) => ({ name: String(i), cells: [c, greedy!.real[i]!] }))} />
      <Chart title="Adaptive Gate: announced and true success" evidence="synthetic" kind="line" x="Candidate" columns={[{ label: "Announced", at: "", as: "pct" }, { label: "True", at: "", as: "pct" }]}
        rows={gate!.claimed.map((c, i) => ({ name: String(i), cells: [c, gate!.real[i]!] }))} /></div></div>;
}
