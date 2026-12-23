import Link from "next/link";
import { notFound } from "next/navigation";

import { DETAIL, PRODUCTS, type Product, fetchDetail, listProduct } from "@/lib/api.ts";

import { Problem } from "../../../ui.tsx";
import { TITLES } from "@/lib/titles.ts";

export const dynamic = "force-dynamic";

export default async function ProductItem({ params }: { params: Promise<{ product: string; id: string }> }) {
  const { product, id } = await params;
  if (!(PRODUCTS as readonly string[]).includes(product)) notFound();
  const name = product as Product;
  const views = await Promise.all(DETAIL[name].map(async ([title, path]) => [title, await fetchDetail(path(id))] as const));
  // FailureBank has no single-item route: show the list summary of this record.
  const summary = DETAIL[name].length === 0 ? await listProduct(name, 0) : undefined;
  const own = summary?.ok ? summary.data.items.find((i) => i.id === id) : undefined;
  return (
    <>
      <p><Link href={`/app/${name}`}>← {TITLES[name][0]}</Link></p>
      <h1 className="mono">{id}</h1>
      {own ? <div className="panel"><h2>Record</h2><pre className="json">{JSON.stringify(own, null, 2)}</pre></div> : null}
      {summary && !own ? <Problem message="Not found among the 50 most recent records." /> : null}
      {views.map(([title, result]) => (
        <div className="panel" key={title}>
          <h2>{title}</h2>
          {result.ok ? <pre className="json">{JSON.stringify(result.data, null, 2)}</pre> : <p className="muted">{result.message}</p>}
        </div>
      ))}
    </>
  );
}
