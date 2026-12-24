"use client";

import { type ChangeEvent, useActionState, useState } from "react";

import { type Checked, type Prepared, observeAudit, prepareAudit } from "./actions.ts";

/** Two roles, two keys: the manager commits and draws, the observer checks its own copies in the drawn order. */
export function AuditWorkbench() {
  const [plan, prepare, preparing] = useActionState<Prepared, FormData>(prepareAudit, {});
  const [result, observe, observing] = useActionState<Checked, FormData>(observeAudit, {});
  // Controlled: React resets uncontrolled fields after each action, and the keys must survive a second run.
  const [manager, setManager] = useState(""), [observer, setObserver] = useState(""), [observerId, setObserverId] = useState("");
  const keyField = (name: string, value: string, set: (v: string) => void) => ({
    name, value, type: "password", autoComplete: "off", required: true, maxLength: 140, placeholder: "ais_…",
    onChange: (e: ChangeEvent<HTMLInputElement>) => set(e.target.value.trim()),
  });
  const order = plan.job ? [...(plan.critical ?? []), ...(plan.order ?? [])] : [];
  return <>
    <form action={prepare} className="form panel">
      <h2>1 · Manager: commit the population and draw the sample</h2>
      <label>Manager API key (product audit)<input {...keyField("manager", manager, setManager)} /></label>
      <label>Observer key ID<input name="observer_id" className="mono" autoComplete="off" required maxLength={32} placeholder="32 hexadecimal characters" value={observerId} onChange={(e) => setObserverId(e.target.value.trim())} /></label>
      <label>The files to audit (the whole population, 4 MB in all)<input name="files" type="file" multiple required /></label>
      <label>Critical files, always checked (names, comma separated)<input name="critical" className="mono" maxLength={2000} placeholder="contract.pdf" /></label>
      <label>What a correct file is (the criterion, committed as a digest)<input name="criterion" maxLength={500} defaultValue="file is correct" /></label>
      <div className="row">
        <label>Minimum coverage<input name="minimum_coverage" inputMode="decimal" defaultValue="0.9" maxLength={12} /></label>
        <label>Risk limit<input name="risk_limit" inputMode="decimal" defaultValue="0.05" maxLength={12} /></label>
      </div>
      <label className="check"><input name="solo" type="checkbox" /> I made both keys myself (solo: recorded in the certificate)</label>
      <label className="check"><input name="consent" type="checkbox" required /> I accept a statistical guarantee for the sampled part: critical files stay exhaustive.</label>
      <button disabled={preparing}>{preparing ? "Committing and drawing…" : "Commit and draw the sample"}</button>
      {plan.error ? <p className="alert" role="alert">{plan.error}</p> : null}
      {plan.job ? <div className="alert neutral" role="status">
        Audit <span className="mono">{plan.job}</span> · population {plan.population} sampled files · risk limit {plan.riskLimit} · separation {plan.separation}.
        Check in this order: <span className="mono">{order.join(" → ")}</span>
      </div> : null}
    </form>
    {plan.job ? <form action={observe} className="form panel">
      <h2>2 · Observer: check your own copies, in the drawn order</h2>
      <input type="hidden" name="plan" value={JSON.stringify({ job: plan.job, scope: plan.scope, order: plan.order, critical: plan.critical })} />
      <label>Observer API key<input {...keyField("observer", observer, setObserver)} /></label>
      <label>Your copies of the files (the API refuses a copy that differs from the committed bytes)<input name="files" type="file" multiple required /></label>
      <fieldset><legend>Files that fail the criterion</legend>
        {order.map((item) => <label className="check" key={item}><input type="checkbox" name="failing" value={item} /> <span className="mono">{item}</span></label>)}
      </fieldset>
      <label>Manager API key, for the decision and the certificate<input {...keyField("manager", manager, setManager)} /></label>
      <button disabled={observing}>{observing ? "Checking…" : "Record the checks and decide"}</button>
      {result.error ? <p className="alert" role="alert">{result.error}</p> : null}
      {result.checked?.length ? <p role="status">Checked: {result.checked.map((c) => `${c.item} (${c.verdict === "success" ? "correct" : "fails"})`).join(", ")}</p> : null}
      {result.stoppedAt ? <p className="alert neutral" role="status">The audit stays open: give <span className="mono">{result.stoppedAt}</span>, the next file of the drawn order, and run again.</p> : null}
      {result.decision ? <div className="panel">
        <p><strong>Decision: {result.decision}</strong>{result.violations?.length ? <> · unmet: <span className="mono">{result.violations.join(", ")}</span></> : null} · sequential test: {result.state}</p>
        <p className="mono">{result.signature}</p>
        <details><summary>Signed certificate</summary><pre className="json" tabIndex={0}>{result.certificate}</pre></details>
      </div> : null}
    </form> : null}
  </>;
}
