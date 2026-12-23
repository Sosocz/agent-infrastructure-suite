import type { Metadata } from "next";
import { cookies } from "next/headers";
import Link from "next/link";

import { session } from "@/lib/api.ts";
import { CATALOG } from "@/lib/catalog.ts";
import { MobileNav, ThemeToggle } from "./nav.tsx";
import "./fonts/fonts.css";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "AIS — Agent Infrastructure Suite", template: "%s · AIS" },
  description: "Define mission criteria, check evidence, coordinate agents and reuse validated work through API or MCP.",
  robots: { index: false, follow: false },
};

const NAV: [string, string][] = [
  ["/products", "Products"], ["/missions", "Missions"], ["/docs", "Docs"],
  ["/playground", "Playground"], ["/research", "Research"], ["/lab", "Lab"], ["/pricing", "Pricing"],
];

const FOOTER: Record<string, [string, string][]> = {
  Products: CATALOG.filter(p => p.category === "Products").map(p => ["/products/" + p.id, p.name]),
  Developers: [["/missions", "Sample missions"], ["/docs/quickstart", "Quickstart"], ["/docs/reference", "API reference"],
    ["/docs/sdks", "SDKs"], ["/docs/mcp", "MCP server"], ["/docs/self-hosting", "Self-hosting"]],
  Workspace: [["/app", "Dashboard"], ["/app/missions", "My missions"], ["/app/keys", "API keys"],
    ["/app/members", "Members"], ["/app/billing", "Usage & billing"], ["/app/account", "Settings"]],
  Project: [["/research", "Research"], ["/security", "Security"], ["/support", "Support"],
    ["/legal/terms", "Terms"], ["/legal/privacy", "Privacy"], ["/legal/licenses", "Licences"]],
};

function Brand() {
  return <Link href="/" className="brand" aria-label="AIS home">
    <span className="ais-mark" aria-hidden="true"><i /><i /><i /></span>AIS
  </Link>;
}

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const [current, jar] = await Promise.all([session(), cookies()]);
  const dark = jar.get("ais_theme")?.value === "dark";
  return <html lang="en" data-theme={dark ? "dark" : "light"}>
    <body>
      <a className="skip" href="#main">Skip to content</a>
      <header className="site-header"><div className="inner">
        <Brand />
        <MobileNav items={NAV} />
        <div className="navright">
          <ThemeToggle />
          {current.token ? <Link className="button secondary" href="/app">Dashboard</Link> : <>
            <Link className="navlink" href="/login">Sign in</Link>
            <Link className="button secondary" href="/signup">Sign up</Link>
          </>}
        </div>
      </div></header>
      <div className="frame"><main id="main">{children}</main></div>
      <footer className="site-footer"><div className="inner">
        <div className="footer-grid"><div><Brand /><p>Agent Infrastructure Suite</p></div>
          {Object.entries(FOOTER).map(([group, links]) => <div key={group}>
            <h3>{group}</h3><ul>{links.map(([href, label]) => <li key={href}><Link href={href}>{label}</Link></li>)}</ul>
          </div>)}
        </div>
        <div className="footer-base"><span>AIS · Local pilot</span><Link href="/status">API status →</Link></div>
      </div></footer>
    </body>
  </html>;
}
