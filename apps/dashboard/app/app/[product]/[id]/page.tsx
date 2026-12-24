import Link from "next/link";
import { notFound } from "next/navigation";

import { DETAIL, PRODUCTS, type Product, fetchDetail, listProduct } from "@/lib/api.ts";
import { TransferCheckForm } from "../../../forms.tsx";

import { Problem } from "../../../ui.tsx";
import { TITLES } from "@/lib/titles.ts";

export const dynamic = "force-dynamic";

export default async function ProductItem({ params, searchParams }: {
  params: Promise<{ product: string; id: string }>;
  searchParams: Promise<{ offset?: string }>;
}) {
  const { product, id } = await params;
  const raw = Number((await searchParams).offset ?? 0);
  const offset = Number.isInteger(raw) && raw >= 0 ? raw : 0;
  if (!(PRODUCTS as readonly string[]).includes(product)) notFound();
  const name = product as Product;
  const views = await Promise.all(DETAIL[name].map(async ([title, path]) => [title, await fetchDetail(path(id))] as const));
  // FailureBank has no single-item route: read the list page the link came from.
  const summary = DETAIL[name].length === 0 ? await listProduct(name, offset) : undefined;
  const own = summary?.ok ? summary.data.items.find((i) => i.id === id) : undefined;
  return (
    <>
      <p><Link href={`/app/${name}`}>← {TITLES[name][0]}</Link></p>
      <h1 className="mono">{id}</h1>
      {own ? <div className="panel"><h2>Record</h2><pre className="json">{JSON.stringify(own, null, 2)}</pre></div> : null}
      {summary && !summary.ok ? <Problem message={summary.message} /> : null}
      {summary?.ok && !own ? <Problem message="This record is not on the list page it was opened from. Open it again from the list." /> : null}
      {name === "transfers" && views[0]?.[1].ok ? (() => {
        const body = views[0][1].data as { plan?: { ready?: string[]; required_results?: string[] }; reusable?: string[]; evidence?: string };
        const required = body.plan?.required_results ?? [];
        return <div className="panel">
          <h2>Resume this mission</h2>
          <p>Ready to start: <span className="mono">{(body.plan?.ready ?? []).join(", ") || "nothing"}</span> · results the next agent needs: <span className="mono">{required.join(", ") || "none"}</span> · evidence: {body.evidence === "computed" ? "bytes checked by the API" : "digests declared by the sender"}</p>
          <TransferCheckForm id={id} required={required} />
        </div>;
      })() : null}
      {views.map(([title, result]) => (
        <div className="panel" key={title}>
          <h2>{title}</h2>
          {result.ok ? <pre className="json">{JSON.stringify(result.data, null, 2)}</pre> : <p className="muted">{result.message}</p>}
        </div>
      ))}
    </>
  );
}
