"use client";
import { useActionState, useEffect, useState } from "react";
import type { TestCatalog, TestCheckout } from "@/lib/api.ts";
import { money } from "@/lib/format.ts";
import { testPurchase, settleTestPurchase } from "../../actions.ts";

function Outcome({ checkout }: { checkout: string }) {
  const [state, action, pending] = useActionState(settleTestPurchase, undefined);
  return <form action={action} className="form"><input type="hidden" name="checkout" value={checkout} />
    <label>Simulated result<select name="outcome"><option value="paid">Payment succeeds</option><option value="declined">Payment is declined</option></select></label>
    <button disabled={pending}>{pending ? "Applying…" : "Apply simulated result"}</button>
    {state?.error ? <p className="alert" role="alert">{state.error}</p> : null}
    {state?.info ? <p role="status">{state.info}</p> : null}
  </form>;
}
export function Purchases({ catalog, history }: { catalog: TestCatalog; history: TestCheckout[] }) {
  const [kind, setKind] = useState<"credits" | "subscription">("credits");
  const [identity, setIdentity] = useState("");
  useEffect(() => setIdentity(crypto.randomUUID()), []);
  const [state, action, pending] = useActionState(testPurchase, undefined);
  const items = kind === "credits" ? catalog.credits : catalog.subscriptions;
  return <div className="panel"><h2>Local test purchases</h2>
    <p>These controls simulate a payment inside a dedicated local test database. No card is collected and no funds move.</p>
    <form action={action} className="form">
      <label>Purchase type<select name="kind" value={kind} onChange={event => {
        setKind(event.target.value as typeof kind); setIdentity(crypto.randomUUID());
      }}><option value="credits">Request credit pack</option><option value="subscription">Subscription activation</option></select></label>
      <label>Configured test item<select name="selection" key={kind}>
        {Object.entries(items).map(([id,item]) => <option key={id} value={id}>{id} · {item.credits} credits · {money(item.amount_micros)} EUR simulated</option>)}
      </select></label>
      <input type="hidden" name="request_id" value={identity} />
      <button disabled={pending || !identity || !Object.keys(items).length}>{pending ? "Creating…" : "Create test checkout"}</button>
      <button className="secondary" type="button" onClick={() => setIdentity(crypto.randomUUID())}>Start a separate purchase</button>
    </form>
    {state?.error ? <p role="alert" className="alert">{state.error}</p> : null}
    {state?.info ? <p>{state.info}</p> : null}
    {state?.checkout ? <Outcome key={state.checkout} checkout={state.checkout} /> : null}
    <p className="muted">Retries keep the same identity and fulfillment adds credits once. Subscription activation changes the test organization's plan. Recurring collection requires a payment provider.</p>
    <h3>Recent checkouts</h3>
    <p className="muted">Latest 50 records. Reloading preserves pending purchases. Full history is available through the paginated API.</p>
    {history.map(item => <details className="endpoint" key={item.id}><summary>{item.selection} · {item.state} · {item.credits} credits</summary>
      <p className="mono">{item.id}</p><p>{money(item.amount_micros)} EUR simulated</p>
      {item.state === "pending" ? <Outcome checkout={item.id} /> : null}
    </details>)}
  </div>;
}

