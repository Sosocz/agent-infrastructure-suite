"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

export function MobileNav({ items }: { items: [string, string][] }) {
  const [open, setOpen] = useState(false);
  const path = usePathname();
  useEffect(() => { setOpen(false); }, [path]);
  return <div className="navgroup" onKeyDown={event => {
    if (event.key === "Escape" && open) {
      setOpen(false);
      event.currentTarget.querySelector("button")?.focus();
    }
  }}>
    <button className="menu-toggle" aria-expanded={open} aria-controls="mainnav" onClick={() => setOpen(!open)}>Menu</button>
    <nav id="mainnav" className={open ? "mainnav open" : "mainnav"} aria-label="Main" onClick={() => setOpen(false)}>
      {items.map(([href, text]) => <Link key={href} href={href}
        aria-current={path === href || path.startsWith(href + "/") ? "page" : undefined}>{text}</Link>)}
    </nav>
  </div>;
}

export function ThemeToggle() {
  return <button className="theme-switch secondary" aria-label="Switch light or dark theme" onClick={() => {
    const root = document.documentElement;
    root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
    document.cookie = "ais_theme=" + root.dataset.theme + "; Path=/; Max-Age=31536000; SameSite=Lax";
  }}><span aria-hidden="true" /></button>;
}
