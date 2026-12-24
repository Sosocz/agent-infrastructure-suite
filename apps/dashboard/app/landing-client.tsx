"use client";
/* Interactive parts of the AIS home page. */
import Link from "next/link";
import { useState } from "react";

import { EXAMPLES, type DemoResult } from "@/lib/playground.ts";
import type { MissionResult } from "@/lib/verify-mission.ts";

import { runHero, runMission } from "./hero-actions.ts";

const TABS = {
  verify: { label: "Verify", path: "verify/prepare", text: "Two files, two proofs, one signed decision." },
  independence: { label: "Independence", path: EXAMPLES.independence.path, text: "Three reviewers, two sources." },
  topology: { label: "Topology", path: EXAMPLES.topology.path, text: "Two tasks, one budget, one deadline." },
} as const;
type Tab = keyof typeof TABS;

const PLAN = [
  ["Commit the criteria", "POST /v1/verify/prepare"], ["First proof, then status", "GET /v1/verify/{id}/status"],
  ["Second proof, then decision", "POST /v1/verify/{id}/finalize"], ["Check the certificate", "POST /v1/verify/{id}/check"],
] as const;

/** Runs one of three fixed examples on the live AIS API and shows what it answered. */
export function Composer({ enabled = true }: { enabled?: boolean }) {
  const [tab, setTab] = useState<Tab>("verify");
  const [busy, setBusy] = useState(false);
  const [mission, setMission] = useState<MissionResult | null>(null);
  const [result, setResult] = useState<DemoResult | null>(null);
  const pick = (next: Tab) => { setTab(next); setMission(null); setResult(null); };
  async function run() {
    setBusy(true); setMission(null); setResult(null);
    try {
      if (tab === "verify") setMission(await runMission()); else setResult(await runHero(tab));
    } catch { setResult({ error: "Network error." }); } finally { setBusy(false); }
  }
  const error = mission?.error ?? result?.error;
  const done = mission?.steps ?? result?.output;
  const ms = mission?.elapsedMs ?? result?.elapsedMs;
  return <>
    <div className="ail-composer">
      <div className="ail-composer-input">
        <span className="ail-mono">POST /v1/{TABS[tab].path}</span>
        <span className="ail-muted ail-hide-sm">{TABS[tab].text}</span>
      </div>
      <div className="ail-composer-bar">
        <div className="ail-seg" role="group" aria-label="Example">
          {(Object.keys(TABS) as Tab[]).map(k => <button key={k} type="button" aria-pressed={k === tab} disabled={busy}
            onClick={() => pick(k)}>{TABS[k].label}</button>)}
        </div>
        <button type="button" className="ail-run" onClick={run} disabled={busy || !enabled} aria-label={enabled ? "Run on the live API" : "Live demonstration not enabled on this deployment"}>{busy ? "…" : "→"}</button>
      </div>
    </div>
    <div className="ail-window">
      <div className="ail-window-bar"><i aria-hidden="true" /><i aria-hidden="true" /><i aria-hidden="true" /><span className="ail-mono">{tab === "verify" ? "mission" : "request.json"}</span>
        <span className="ail-tag">{!enabled ? "[ OFF ]" : busy ? "[ RUNNING ]" : error ? "[ ERROR ]" : done ? "[ LIVE ]" : "[ READY ]"}</span></div>
      <div aria-live="polite">
        {error ? <p className="ail-window-error">{error}</p>
          : tab === "verify" ? <ol className="ail-steps">{(mission?.steps ?? PLAN.map(([label, call]) => ({ label, call, outcome: "—", state: "idle" }))).map((s, i) =>
            <li key={s.label} className={"s-" + s.state}><b className="ail-mono">{i + 1}</b><span>{s.label}<small className="ail-mono">{s.call}</small></span>
              <em className="ail-mono">{busy ? "…" : s.outcome}</em></li>)}</ol>
          : <pre className="ail-code" tabIndex={0} aria-label="Request or response">{result?.output ?? JSON.stringify({ request_id: "<unique id>", ...EXAMPLES[tab].body }, null, 2)}</pre>}
        {mission?.certificate ? <details className="ail-cert"><summary>Signed certificate</summary><pre className="ail-code" tabIndex={0}>{mission.certificate}</pre></details> : null}
      </div>
      <p className="ail-window-foot">{!enabled ? "The live demonstration is not enabled on this deployment. Use the playground with your own key." : done ? `Answered by this site's AIS API in ${ms} ms.` : "Press the arrow to run this on the live API. Synthetic data only."}</p>
    </div>
  </>;
}

/** Code samples with line numbers and a copy button. */
export function CodeTabs({ tabs }: { tabs: { label: string; title?: string; code: string }[] }) {
  const [i, setI] = useState(0);
  const [copied, setCopied] = useState(false);
  const tab = tabs[i]!;
  return <div className="ail-codetabs">
    <div className="ail-codetabs-bar">
      <div role="group" aria-label="Language">{tabs.map((t, n) => <button key={t.label} aria-pressed={n === i}
        type="button" onClick={() => { setI(n); setCopied(false); }}>{t.label}</button>)}</div>
      <button type="button" className="copy ail-copy" onClick={async () => {
        try { await navigator.clipboard.writeText(tab.code); setCopied(true); } catch { setCopied(false); }
      }}>{copied ? "Copied" : "Copy code"}</button>
    </div>
    {tab.title ? <div className="ail-codetabs-file ail-mono">{tab.title}</div> : null}
    <pre className="ail-code numbered" tabIndex={0} aria-label={tab.label + " code"}>{tab.code.split("\n").map((line, n) =>
      <span key={n} data-n={n + 1}>{line}{"\n"}</span>)}</pre>
  </div>;
}

export type UseCase = { id: string; title: string; text: string; href: string; steps: [string, string][]; limit: string };

/** Use cases on the left, the API calls of the selected one on the right. */
export function UseCases({ cases }: { cases: UseCase[] }) {
  const [i, setI] = useState(0);
  const c = cases[i]!;
  return <div className="ail-usecases">
    <div className="ail-uc-list" role="group" aria-label="Use cases">
      {cases.map((u, n) => <button key={u.id} type="button" aria-pressed={n === i} onClick={() => setI(n)}>
        <strong>{u.title}</strong><span>{u.text}</span></button>)}
    </div>
    <div className="ail-uc-panel" aria-live="polite">
      <div className="ail-uc-head"><span className="ail-dot" />{c.title}, step by step</div>
      <table><tbody>{c.steps.map(([a, b]) => <tr key={a}><th scope="row">{a}</th><td className="ail-mono">{b}</td></tr>)}</tbody></table>
      <div className="ail-uc-limit"><span className="ail-badge">Limit</span><p>{c.limit}</p></div>
      <Link href={c.href} className="ail-more">Learn more ›</Link>
    </div>
  </div>;
}
