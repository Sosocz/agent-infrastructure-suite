import Link from "next/link";

import { PAGE_SIZE, listJobs } from "@/lib/api.ts";
import { EMPTY, dateTime, money, percent } from "@/lib/format.ts";

import { ContractBadge, Problem, Status } from "../../ui.tsx";

export const dynamic = "force-dynamic";

export default async function Missions({ searchParams }: { searchParams: Promise<{ offset?: string }> }) {
  const raw = Number((await searchParams).offset ?? 0);
  const offset = Number.isInteger(raw) && raw >= 0 ? raw : 0;
  const result = await listJobs(offset);
  return (
    <>
      <h1>Missions</h1>
      <p><Link href="/app/missions/new" className="button">New mission</Link></p>
      <p className="muted">Coverage, Contract and Economics, read live from the API. Only observer proofs count as validated; agent claims are shown apart.</p>
      {!result.ok ? (
        <Problem message={result.message} />
      ) : result.data.length === 0 ? (
        <Problem neutral message={offset ? "No more missions on this page." : "No mission yet. Create one with your API key (see Docs)."} />
      ) : (
        <div className="panel">
          <table>
            <thead>
              <tr>
                <th>Mission</th><th>Status</th><th className="num">Proven / expected</th><th className="num">Coverage</th>
                <th className="num">Weighted</th><th className="num">Claimed</th><th className="num">Total cost</th><th>Contract</th><th>Created</th>
              </tr>
            </thead>
            <tbody>
              {result.data.map((job) => (
                <tr key={job.id}>
                  <td>
                    <Link href={`/app/missions/${encodeURIComponent(job.id)}`}>{job.name}</Link>
                    <div className="muted mono">{job.id}</div>
                  </td>
                  <td><Status value={job.status} /></td>
                  <td className="num">{job.expected === undefined ? EMPTY : `${job.validated} / ${job.expected}`}</td>
                  <td className="num">{percent(job.ratio)}</td>
                  <td className="num">{percent(job.weighted_ratio)}</td>
                  <td className="num">
                    {job.claimed ?? EMPTY}
                    {job.overclaimed ? <div className="badge bad">{`${job.overclaimed} unproven`}</div> : null}
                    {job.critical_missing_count ? <div className="badge bad">{`${job.critical_missing_count} critical missing`}</div> : null}
                  </td>
                  <td className="num">
                    {money(job.costs?.total_micros)}
                    {job.costs && !job.costs.settled && job.costs.charges > 0 ? <div className="muted">not billed yet</div> : null}
                  </td>
                  <td><ContractBadge contract={job.contract} /></td>
                  <td className="muted">{dateTime(job.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <nav className="pager">
            {offset > 0 ? <Link href={`/app/missions?offset=${Math.max(0, offset - PAGE_SIZE)}`}>← Newer</Link> : null}
            {result.data.length === PAGE_SIZE ? <Link href={`/app/missions?offset=${offset + PAGE_SIZE}`}>Older →</Link> : null}
          </nav>
        </div>
      )}
    </>
  );
}
