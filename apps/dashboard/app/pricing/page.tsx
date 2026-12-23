import type { Metadata } from "next";
import Link from "next/link";

import { plans } from "@/lib/api.ts";
import { CATALOG } from "@/lib/catalog.ts";
import { money } from "@/lib/format.ts";

import { PageHead } from "../site.tsx";
import { Estimate } from "./estimate.tsx";

export const metadata: Metadata = { title: "Pricing" };
export const dynamic = "force-dynamic";

const MODULE_NAME: Record<string, string> = { contracts: "Agent Contract", ...Object.fromEntries(CATALOG.map(e => [e.id, e.name])) };

export default async function Pricing() {
  const catalog = await plans();
  const entries = catalog.ok ? Object.entries(catalog.data) : [];
  return <section>
    <PageHead eyebrow="Local pilot · Simulated billing" title="Plans and usage limits"
      lead="These plans and quotas come from the configured API. Prices shown here are for testing only." />
    {!catalog.ok ? <p role="alert" className="alert">{catalog.message}</p> :
      <div className="plans">{entries.map(([id, plan], i) => <article className={i === 0 ? "plan featured" : "plan"} key={id}>
        <div className="row" style={{ justifyContent: "space-between" }}><h2>{plan.label}</h2>{plan.self_service ? <span className="badge accent">Self-service</span> : <span className="badge neutral">On request</span>}</div>
        <p className="price">{plan.monthly_price_micros === null ? "Price not set" : money(plan.monthly_price_micros) + " EUR"}<span className="muted small" style={{ fontWeight: 400 }}>{plan.monthly_price_micros === null ? "" : " / month"}</span></p>
        <dl>
          <dt>Requests / month</dt><dd>{plan.requests_per_month === null ? "No cap" : plan.requests_per_month.toLocaleString("en-US")}</dd>
          <dt>API keys</dt><dd>{plan.max_api_keys.toLocaleString("en-US")}</dd>
          <dt>At quota</dt><dd>{plan.hard_limit ? "Refused" : "Metered overage"}</dd>
          <dt>Overage / 1,000</dt><dd>{plan.price_per_1000_requests_micros === null ? "Not set" : money(plan.price_per_1000_requests_micros) + " EUR"}</dd>
          <dt>Products</dt><dd>{plan.modules.length}</dd>
        </dl>
        <details><summary className="small muted" style={{ cursor: "pointer" }}>Included products</summary>
          <ul className="chips" style={{ marginTop: 8 }}>{plan.modules.map(m => <li key={m}>{MODULE_NAME[m] ?? m}</li>)}</ul></details>
        <div className="foot">{plan.self_service ? <Link className="button" style={{ width: "100%" }} href="/signup">Start with {plan.label}</Link>
          : <span className="muted small">Activated by the operator.</span>}</div>
      </article>)}</div>}
    <div className="split" style={{ marginTop: 32 }}>
      {catalog.ok ? <Estimate plans={catalog.data} /> : <div />}
      <div className="panel"><h2>How usage is counted</h2>
        <ul className="plain muted">
          <li>Metering counts admitted operations under each product's idempotence contract. A retry with the same request identity is not counted twice; a new identity is a new operation.</li>
          <li>Platform credits can be enabled per operation. The console shows your real counters, balance and invoice preview.</li>
          <li>Payments: only a local test simulator exists. No real payment is taken.</li>
        </ul>
        <Link href="/app/billing">View your organization's usage →</Link>
      </div>
    </div>
  </section>;
}
