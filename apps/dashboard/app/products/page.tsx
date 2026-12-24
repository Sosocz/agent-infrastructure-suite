import type { Metadata } from "next";

import { CATALOG, CATEGORIES, CATEGORY_TEXT } from "@/lib/catalog.ts";

import { PageHead } from "../site.tsx";
import { Catalog } from "./catalog.tsx";

export const metadata: Metadata = { title: "Products" };

export default function Products() {
  return <section>
    <PageHead eyebrow="Catalog" title="Products and modules"
      lead={`Six products and ${CATALOG.filter(e => e.category !== "Products").length} modules on one platform. Each is enabled per API key, documented with its routes and its limits.`} />
    <Catalog entries={CATALOG.map(({ id, name, short, question, category }) => ({ id, name, short, question, category }))}
      categories={CATEGORIES} text={CATEGORY_TEXT} />
  </section>;
}
