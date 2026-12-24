"use client";

import { useActionState } from "react";
import type { MissionResult } from "@/lib/verify-mission.ts";
import { runVerify } from "./actions.ts";

/** Runs one real Verify mission with the visitor's manager and observer keys, then checks its certificate. */
export function VerifyMission() {
  const [state, action, pending] = useActionState<MissionResult, FormData>(runVerify, {});
  return <div className="workbench">
    <form action={action} className="form panel" style={{ marginTop: 0 }}>
      <p className="muted">Commits the digests of two synthetic files, records one observer proof per file, asks for the decision and has the certificate signed and checked. Every step is a real call to this site&apos;s API.</p>
      <label>Manager API key (product verify)<input name="manager" type="password" autoComplete="off" required maxLength={140} placeholder="ais_…" /></label>
      <label>Observer API key (product verify)<input name="observer" type="password" autoComplete="off" required maxLength={140} placeholder="ais_…" /></label>
      <label>Observer key ID<input name="observer_id" className="mono" autoComplete="off" required maxLength={32} placeholder="32 hexadecimal characters" /></label>
      <label className="check"><input name="solo" type="checkbox" /> I made both keys myself (solo: the certificate records that no second person observed)</label>
      <label className="check"><input name="consent" type="checkbox" required /> Run these metered operations and store the mission in my keys&apos; organization.</label>
      <button disabled={pending}>{pending ? "Waiting for AIS…" : "Run the Verify mission"}</button>
    </form>
    <section className="panel result" style={{ marginTop: 0 }} aria-live="polite" aria-busy={pending}><h2>What the API answered</h2>
      {state.error ? <p className="alert" role="alert">{state.error}</p> : null}
      {state.steps ? <ol>{state.steps.map(s => <li key={s.label}><strong>{s.label}</strong> <span className="mono muted">{s.call}</span><br />{s.outcome}</li>)}</ol> : null}
      {state.elapsedMs !== undefined ? <p className="mono">{state.elapsedMs} ms in all</p> : null}
      {state.certificate ? <details><summary>Signed certificate</summary><pre className="json" tabIndex={0}>{state.certificate}</pre></details> : null}
      {!state.error && !state.steps ? <p className="muted">Run the mission to see each decision and the certificate check.</p> : null}
    </section>
  </div>;
}
