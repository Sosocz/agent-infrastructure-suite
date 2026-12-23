"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const ITEMS: [string, string][] = [["/lab", "Experiments"], ["/lab/failures", "What failed"], ["/lab/reproduce", "Reproduce"], ["/lab/open", "Open questions"], ["/lab/compare", "Compare"], ["/lab/maths", "Mathematics"], ["/lab/library", "Publications"]];

export function LabNav() {
  const path = usePathname(), others = ITEMS.slice(1).map(([href]) => href);
  return <nav aria-label="Laboratory">{ITEMS.map(([href, label]) => {
    const here = href === "/lab" ? path.startsWith("/lab") && !others.includes(path) : path === href;
    return <Link key={href} href={href} aria-current={here ? "page" : undefined}>{label}</Link>;
  })}</nav>;
}
