"use client";

import { useState } from "react";
import type { PlanSpec } from "@/lib/api.ts";

function eur(value: bigint) {
  return (value / 1000000n).toString() + "." + (value % 1000000n).toString().padStart(6, "0");
}

export function Estimate({ plans }: { plans: Record<string, PlanSpec> }) {
  const [selected, setSelected] = useState(Object.keys(plans)[0] ?? "");
  const [requests, setRequests] = useState("1000");
  const plan = plans[selected];
  if (!plan) return null;
  const valid = /^\d{1,10}$/.test(requests) && Number(requests) <= 1_000_000_000;
  const count = valid ? Number(requests) : 0;
  const overage = plan.requests_per_month === null ? 0 : Math.max(0, count - plan.requests_per_month);
  const known = plan.monthly_price_micros !== null && plan.price_per_1000_requests_micros !== null
    && Number.isSafeInteger(plan.monthly_price_micros) && Number.isSafeInteger(plan.price_per_1000_requests_micros);
  const capped = plan.hard_limit && overage > 0;
  const total = known ? BigInt(plan.monthly_price_micros!) + BigInt(Math.ceil(overage / 1000)) * BigInt(plan.price_per_1000_requests_micros!) : null;
  return <section className="panel" style={{ marginTop: 0 }}><h2>Estimate a month</h2>
    <div className="form"><label>Plan<select value={selected} onChange={event => setSelected(event.target.value)}>{Object.entries(plans).map(([id, value]) => <option value={id} key={id}>{value.label}</option>)}</select></label>
      <label>API requests per UTC month<input type="number" min="0" max="1000000000" step="1" value={requests} onChange={event => setRequests(event.target.value)} /></label>
    </div><div aria-live="polite">
      {!valid ? <p>Enter a whole request count between 0 and 1,000,000,000.</p> :
        <><p>{overage.toLocaleString("en-US")} requests above the included quota.</p>
          <p>{capped ? "This volume exceeds the hard limit on the selected plan." :
            total === null ? "Amount pending operator-configured prices." : eur(total) + " EUR estimated plan and overage amount."}</p></>}
    </div><p className="muted">Uses the live plan's included quota and price per started block of 1,000 overage requests. Product-rate breakdowns remain separate. This estimate creates no purchase.</p>
  </section>;
}

