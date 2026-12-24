import Link from "next/link";

import { auditStatus, contractReport, costReport, coverageJob, discrepancies, missingItems } from "@/lib/api.ts";
import type { Result } from "@/lib/api.ts";
import { EMPTY, VIOLATION_LABELS, dateTime, fraction, label, money, percent } from "@/lib/format.ts";

import { closeMission, startAudit } from "../../../actions.ts";
import { Decision, Problem, Status } from "../../../ui.tsx";
import { message } from "@/lib/api.ts";

/** Item IDs in manifest order; nothing when the API omits the field. */
function ItemList({ title, items }: { title: string; items?: string[] }) {
  if (!items?.length) return null;
  return (
    <>
      <p>{`${title} (${items.length}):`}</p>
      <ul className="chips mono">
        {items.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </>
  );
}

export const dynamic = "force-dynamic";

/** A refused module (403) or a missing contract (404) is not an outage: say it plainly. */
function Section<T>({ title, result, children }: { title: string; result: Result<T>; children: (data: T) => React.ReactNode }) {
  return (
    <section className="panel">
      <h2>{title}</h2>
      {result.ok ? children(result.data) : <p className={result.status >= 500 || result.status === 0 ? "alert" : "muted"}>{result.message}</p>}
    </section>
  );
}

function Fact({ name, value }: { name: string; value: React.ReactNode }) {
  return (
    <div className="fact">
      <dt>{name}</dt>
      <dd>{value}</dd>
    </div>
  );
}

function Breakdown({ values, currency }: { values: Record<string, number>; currency: string }) {
  const rows = Object.entries(values).sort((a, b) => b[1] - a[1]);
  if (!rows.length) return <p className="muted">No spend.</p>;
  return (
    <table>
      <tbody>
        {rows.map(([k, v]) => (
          <tr key={k}>
            <td className="mono">{k}</td>
            <td className="num">{money(v)} {currency}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export default async function JobDetail({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ error?: string }>;
}) {
  const { id } = await params;
  const { error } = await searchParams;
  const [job, missing, gaps, contract, cost, audit] = await Promise.all([
    coverageJob(id),
    missingItems(id),
    discrepancies(id),
    contractReport(id),
    costReport(id),
    auditStatus(id),
  ]);

  if (!job.ok && job.code === "not_found") return <Problem message="Mission not found in this organization." />;
  if (!job.ok && (job.status === 0 || job.status === 401)) return <Problem message={job.message} />;

  return (
    <>
      <p><Link href="/app/missions">← Missions</Link></p>
      <h1>{job.ok ? job.data.name : "Mission"}</h1>
      <p className="muted mono">{id}</p>
      {job.ok ? (
        <p>
          <Status value={job.data.status} />{" "}
          <span className="muted">
            created {dateTime(job.data.created_at)}
            {job.data.closed_at ? ` · closed ${dateTime(job.data.closed_at)}` : " · not closed"}
          </span>
        </p>
      ) : null}
      {error && /^[a-z0-9_]{1,64}$/.test(error) ? <p className="alert" role="alert">{message(error, Number(/^http_(\d{3})$/.exec(error)?.[1] ?? 0))}</p> : null}
      {job.ok && !job.data.closed_at ? (
        <div className="panel actions">
          <h2>Manage</h2>
          <p className="muted">
            Agents and observers record work with their own API keys. Here you can only run manager actions.
          </p>
          <div className="row">
            {audit.ok && audit.data.state === "not_started" ? (
              <form action={startAudit}>
                <input type="hidden" name="id" value={id} />
                <button>Freeze and start the sample audit</button>
              </form>
            ) : null}
            <form action={closeMission}>
              <input type="hidden" name="id" value={id} />
              <label className="check">
                <input type="checkbox" name="confirm" required /> Closing freezes the decision and cannot be undone.
              </label>
              <button className="danger">Close mission</button>
            </form>
          </div>
        </div>
      ) : null}

      <Section title="Coverage (attested proofs)" result={job}>
        {(j) => (
          <>
            <dl className="facts">
              <Fact name="Proven / expected" value={`${j.validated ?? EMPTY} / ${j.expected ?? EMPTY}`} />
              <Fact name="Coverage" value={percent(j.ratio)} />
              <Fact name="Weighted coverage" value={percent(j.weighted_ratio)} />
              <Fact name="Proven weight / total" value={`${j.done_weight ?? EMPTY} / ${j.total_weight ?? EMPTY}`} />
              <Fact name="Claimed by the agent" value={j.claimed ?? EMPTY} />
              <Fact name="Observed failures" value={j.errors ?? EMPTY} />
              <Fact name="Skipped" value={j.skipped ?? EMPTY} />
              <Fact name="Duplicates" value={j.duplicates ?? EMPTY} />
              {j.overclaimed !== undefined ? <Fact name="Claimed, not proven" value={j.overclaimed} /> : null}
              {j.critical_missing_count !== undefined ? <Fact name="Critical missing" value={j.critical_missing_count} /> : null}
              {j.contradictions !== undefined ? <Fact name="Contradictions" value={j.contradictions} /> : null}
            </dl>
            <p className="muted">
              Observed formats: {j.formats?.length ? j.formats.join(", ") : EMPTY}. Only observer proofs with a
              SHA-256 digest count; agent claims are shown apart.
            </p>
          </>
        )}
      </Section>

      <Section title="Missing obligations" result={missing}>
        {(m) => {
          const g = gaps.ok ? gaps.data : undefined;
          return (
            <>
              {m.items.length === 0 ? (
                <p className="muted">No missing obligation.</p>
              ) : (
                <>
                  <p>{`${m.items.length} item${m.items.length > 1 ? "s" : ""} without proof:`}</p>
                  <ul className="chips mono">
                    {m.items.map((item) => (
                      <li key={item}>{item}</li>
                    ))}
                  </ul>
                </>
              )}
              <ItemList title="Critical obligations without proof" items={g?.critical_missing} />
              <ItemList title="Claimed done by the agent, not proven" items={g?.overclaimed_items} />
              <ItemList title="Observed failures, not recovered" items={g?.failed_items} />
              {!gaps.ok && gaps.code === "historical_detail_unavailable" ? <p className="muted">{gaps.message}</p> : null}
            </>
          );
        }}
      </Section>

      <Section title="Contract" result={contract}>
        {(c) => (
          <>
            <p>
              <Decision contract={c} />
              {c.decision === "unknown" ? <span className="muted">{" "}Open mission: the decision becomes final at closure. Provisional violations below.</span> : null}
            </p>
            {c.violations.length ? (
              <ul className="plain">
                {c.violations.map((v) => (
                  <li key={v}>{label(VIOLATION_LABELS, v)} <span className="muted mono">({v})</span></li>
                ))}
              </ul>
            ) : null}
            <p className="muted">
              Certification: {c.certification ? `statistical, risk limit ${c.certification.risk_limit} (${c.certification.state})` : "exhaustive (every item needs its own proof)"}
            </p>
            <h2 style={{ marginTop: 16 }}>Rules fixed before execution</h2>
            <table>
              <tbody>
                {Object.entries(c.rules).filter(([, v]) => v !== null).map(([k, v]) => (
                  <tr key={k}>
                    <td className="mono">{k}</td>
                    <td className="mono">{typeof v === "object" ? JSON.stringify(v) : String(v)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        )}
      </Section>

      {audit.ok ? (
        <section className="panel">
          <h2>Statistical certification (sample audit)</h2>
          <p className="muted">
            Risk limit {audit.data.risk_limit}: the probability of certifying a false coverage claim is at most this
            value. This is a statistical guarantee, not an exhaustive proof. Critical items are still checked one by one.
          </p>
          <dl className="facts">
            <Fact name="State" value={audit.data.state} />
            <Fact name="Guarantee" value={audit.data.guarantee ?? EMPTY} />
            <Fact name="Checked / population" value={`${audit.data.checked} / ${audit.data.population}`} />
            <Fact name="Defects found" value={audit.data.defects} />
            <Fact name="Tolerated defects" value={audit.data.tolerance} />
          </dl>
          {audit.data.next_items?.length ? (
            <>
              <p>Next items to check, in the committed order:</p>
              <ul className="chips mono">{audit.data.next_items.map((i) => <li key={i}>{i}</li>)}</ul>
            </>
          ) : null}
        </section>
      ) : null}

      <Section title="Costs" result={cost}>
        {(c) => (
          <>
            <dl className="facts">
              <Fact name={`Total (${c.currency})`} value={money(c.total_micros)} />
              <Fact name="Billed" value={money(c.billed_micros)} />
              <Fact name="Estimated" value={money(c.estimated_micros)} />
              <Fact name="Of which failed attempts" value={money(c.failed_micros)} />
              <Fact name="Budget" value={c.limit_micros === null ? EMPTY : money(c.limit_micros)} />
              <Fact name="Attempts / charges" value={`${c.attempts} / ${c.charges}`} />
              {c.micros_per_validated_item !== undefined ? (
                <Fact
                  name={`Cost per validated item${fraction(c.micros_per_validated_item).exact ? "" : " (truncated)"}`}
                  value={c.micros_per_validated_item === null ? (c.settled ? "undefined (0 validated)" : "awaiting billing") : fraction(c.micros_per_validated_item).text}
                />
              ) : null}
            </dl>
            <p>
              {c.over_budget ? <span className="badge bad">Over budget</span> : null}{" "}
              {c.charges === 0 ? (
                <span className="muted">No charge received.</span>
              ) : c.settled ? (
                <span className="badge ok">All charges billed</span>
              ) : (
                <span className="badge warn">Some charges still estimated</span>
              )}
            </p>
            <div className="facts" style={{ marginTop: 12 }}>
              <div>
                <h2>By category</h2>
                <Breakdown values={c.by_category} currency={c.currency} />
              </div>
              <div>
                <h2>By model</h2>
                <Breakdown values={c.by_model} currency={c.currency} />
              </div>
            </div>
          </>
        )}
      </Section>
    </>
  );
}
