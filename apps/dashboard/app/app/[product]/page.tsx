import Link from "next/link";
import { notFound } from "next/navigation";

import { PAGE_SIZE, PRODUCTS, type Product, listProduct } from "@/lib/api.ts";
import { TITLES } from "@/lib/titles.ts";
import { dateTime } from "@/lib/format.ts";

import { DatasetForm, FailureForm, KnowledgeForm, TransferForm } from "../../forms.tsx";
import { Problem } from "../../ui.tsx";


export const dynamic = "force-dynamic";

const FORMS: Partial<Record<Product, [string, React.ReactNode]>> = {
  failures: ["Record a failure", <FailureForm key="f" />],
  datasets: ["Register a dataset", <DatasetForm key="d" />],
  knowledge: ["Track a knowledge source", <KnowledgeForm key="k" />],
  transfers: ["Export a transfer", <TransferForm key="t" />],
};

export default async function ProductList({
  params,
  searchParams,
}: {
  params: Promise<{ product: string }>;
  searchParams: Promise<{ offset?: string }>;
}) {
  const { product } = await params;
  if (!(PRODUCTS as readonly string[]).includes(product)) notFound();
  const name = product as Product;
  const raw = Number((await searchParams).offset ?? 0);
  const offset = Number.isInteger(raw) && raw >= 0 ? raw : 0;
  const result = await listProduct(name, offset);
  const columns = result.ok
    ? [...new Set(result.data.items.flatMap((i) => Object.keys(i.summary)))].slice(0, 6)
    : [];
  return (
    <>
      <h1>{TITLES[name][0]}</h1>
      <p className="muted">{TITLES[name][1]}</p>
      {FORMS[name] ? (
        <details className="panel">
          <summary>{FORMS[name]![0]}</summary>
          {FORMS[name]![1]}
        </details>
      ) : (
        <p className="muted">Records are created with an API key (SDK or MCP).</p>
      )}
      {!result.ok ? <Problem message={result.message} /> : result.data.items.length === 0 ? (
        <Problem neutral message="Nothing recorded yet." />
      ) : (
        <div className="panel">
          <table>
            <thead><tr><th>ID</th>{columns.map((c) => <th key={c}>{c}</th>)}<th>Created</th></tr></thead>
            <tbody>
              {result.data.items.map((item) => (
                <tr key={item.id}>
                  <td className="mono"><Link href={`/app/${name}/${encodeURIComponent(item.id)}${offset ? `?offset=${offset}` : ""}`}>{item.id.slice(0, 12)}</Link></td>
                  {columns.map((c) => <td key={c} className="mono">{item.summary[c] === undefined ? "" : String(item.summary[c])}</td>)}
                  <td className="muted">{dateTime(item.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <nav className="pager">
            {offset > 0 ? <Link href={`/app/${name}?offset=${Math.max(0, offset - PAGE_SIZE)}`}>← Newer</Link> : null}
            {result.data.has_more ? <Link href={`/app/${name}?offset=${offset + PAGE_SIZE}`}>Older →</Link> : null}
          </nav>
        </div>
      )}
    </>
  );
}
