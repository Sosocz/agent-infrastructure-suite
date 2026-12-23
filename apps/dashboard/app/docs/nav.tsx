"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

export function DocsNav({ sections }: { sections: [string, [string, string][]][] }) {
  const path = usePathname();
  return <aside className="docs-nav" aria-label="Documentation">
    {sections.map(([title, links]) => <nav key={title} aria-label={title}>
      <div className="group">{title}</div>
      {links.map(([href, text]) => <Link key={href} href={href} aria-current={path === href ? "page" : undefined}>{text}</Link>)}
    </nav>)}
  </aside>;
}
