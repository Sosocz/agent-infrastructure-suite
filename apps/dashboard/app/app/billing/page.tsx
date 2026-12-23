import { me, plans, preview, session, usage, wallet, testCatalog, checkouts } from "@/lib/api.ts";
import { EMPTY, money } from "@/lib/format.ts";
import { Purchases } from "./purchases.tsx";
import { PlanForm } from "./plan.tsx";

export default async function Billing({ searchParams }: { searchParams: Promise<{ period?: string }> }) {
  const requested = (await searchParams).period;
  const period = typeof requested === "string" && /^\d{4}-(0[1-9]|1[0-2])$/.test(requested) ? requested : undefined;
  const [profile, current, catalog] = await Promise.all([me(), session(), plans()]);
  if (!profile.ok) return <p className="alert">{profile.message}</p>;
  const org = profile.data.organizations.find((o) => o.id === current.org) ?? profile.data.organizations[0];
  if (!org) return <p className="alert neutral">Create or join an organization first.</p>;
  const [used, bill, credits, purchasing, history] = await Promise.all([usage(org.id, period), preview(org.id, period), wallet(org.id), org.role === "owner" ? testCatalog(org.id) : Promise.resolve(null), org.role === "owner" ? checkouts(org.id) : Promise.resolve(null)]);
  return (
    <>
      <h1>Usage &amp; billing</h1>
      <p className="badge info">Local pilot · Simulated payments</p>
      <form className="inline" method="get"><label>UTC month <input type="month" name="period" defaultValue={period ?? new Date().toISOString().slice(0, 7)} required /></label><button>View month</button></form>
      <p className="muted">The API meters admitted operations per product and calendar month (UTC). Product-specific idempotence rules govern replays. Portal reads are free.</p>
      <div className="panel"><h2>Credits & payments</h2>
        {credits.ok ? <>
          <dl className="facts"><div className="fact"><dt>Available request credits</dt><dd>{credits.data.balance.toLocaleString("en-US")}</dd></div>
            <div className="fact"><dt>Granted</dt><dd>{credits.data.granted.toLocaleString("en-US")}</dd></div>
            <div className="fact"><dt>Consumed</dt><dd>{credits.data.consumed.toLocaleString("en-US")}</dd></div></dl>
          <p>{credits.data.enabled ? "Request-credit admission is enabled for this plan." : "Request-credit admission is disabled on this plan."}</p>
          {credits.data.costs ? <pre className="json">{JSON.stringify(credits.data.costs, null, 2)}</pre> : null}
        </> : <p className="alert">{credits.message}</p>}
        <p>External collection awaits a payment provider. Local payment testing can be enabled by the operator on a dedicated test database.</p>
        <p className="muted">Synthetic DEMO credits used for provider reservation tests have a separate ledger.</p>
      </div>
      {purchasing?.ok ? <Purchases catalog={purchasing.data} history={history?.ok ? history.data : []} /> : null}
      {org.role === "owner" && catalog.ok ? <PlanForm plans={catalog.data} active={org.plan} /> : null}
      <div className="panel">
        <h2>Usage {used.ok ? used.data.period : ""}</h2>
        {used.ok ? (
          <table>
            <thead><tr><th>Product</th><th className="num">Requests</th></tr></thead>
            <tbody>
              {Object.entries(used.data.by_product).sort((a, b) => b[1] - a[1]).map(([p, n]) => (
                <tr key={p}><td className="mono">{p}</td><td className="num">{n.toLocaleString("en-US")}</td></tr>
              ))}
              <tr><td><strong>Total</strong></td><td className="num"><strong>{used.data.requests.toLocaleString("en-US")}</strong></td></tr>
            </tbody>
          </table>
        ) : <p className="muted">{used.message}</p>}
      </div>
      <div className="panel">
        <h2>Invoice preview</h2>
        <p className="muted">Plan and overage quantities. Credit-pack purchases have their own journal and are outside this preview.</p>
        {bill.ok ? (
          <>
            {bill.data.status === "prices_not_configured" ? <p className="badge info">Prices are not configured yet: quantities only.</p> : null}
            <table>
              <tbody>
                {bill.data.lines.map((l) => (
                  <tr key={l.item}>
                    <td>{l.item === "subscription" ? `Subscription (${l.plan})` : "Requests over quota"}</td>
                    <td className="num">{l.quantity === undefined ? "" : l.quantity.toLocaleString("en-US")}</td>
                    <td className="num">{l.amount_micros === null ? EMPTY : `${money(l.amount_micros)} ${bill.data.currency}`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p><strong>Total preview: {bill.data.total_micros === null ? "Pending configured prices" : money(bill.data.total_micros) + " " + bill.data.currency}</strong></p>
            {bill.data.product_lines.length ? <details><summary>Configured product-rate breakdown</summary>
              <p className="muted">These product calculations are reported separately by the API. The total preview above uses the plan and overage lines.</p>
              <table><thead><tr><th>Product</th><th>Requests</th><th>Rate</th><th>Amount</th></tr></thead>
                <tbody>{bill.data.product_lines.map(line => <tr key={line.product}><td>{line.product}</td><td>{line.quantity}</td>
                  <td>{line.price_micros === null ? "Pending" : money(line.price_micros) + " EUR / " + line.unit_requests}</td>
                  <td>{line.amount_micros === null ? EMPTY : money(line.amount_micros) + " EUR"}</td></tr>)}</tbody>
              </table></details> : null}
            <p className="muted">Invoice preview for the selected period. All payments in this pilot are simulated.</p>
          </>
        ) : <p className="muted">{bill.message}</p>}
      </div>
      <div className="panel">
        <h2>Plans</h2>
        {catalog.ok ? (
          <table>
            <thead><tr><th>Plan</th><th className="num">Requests / month</th><th>Over quota</th><th className="num">API keys</th><th>Price</th></tr></thead>
            <tbody>
              {Object.entries(catalog.data).map(([id, p]) => (
                <tr key={id}>
                  <td>{p.label}{id === org.plan ? <span className="badge ok"> current</span> : null}</td>
                  <td className="num">{p.requests_per_month === null ? "Unlimited" : p.requests_per_month.toLocaleString("en-US")}</td>
                  <td>{p.hard_limit ? "Refused (429)" : "Metered overage"}</td>
                  <td className="num">{p.max_api_keys}</td>
                  <td>{p.monthly_price_micros === null ? "On request" : `${money(p.monthly_price_micros)} EUR / month`}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : <p className="muted">{catalog.message}</p>}
      </div>
    </>
  );
}
