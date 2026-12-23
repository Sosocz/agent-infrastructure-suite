import Link from "next/link";
import { redirect } from "next/navigation";

import { me, session } from "@/lib/api.ts";

import { logout, switchOrganization } from "../actions.ts";

const NAV: [string, [string, string][]][] = [
  ["Workspace", [["/app", "Overview"], ["/app/missions", "Missions"]]],
  ["Records", [["/app/failures", "FailureBank"], ["/app/datasets", "Datasets"], ["/app/transfers", "Transfers"],
    ["/app/experiments", "Experiments"], ["/app/knowledge", "Knowledge"]]],
  ["Organization", [["/app/keys", "API keys"], ["/app/members", "Members"], ["/app/billing", "Usage & billing"], ["/app/account", "Account"]]],
  ["Build", [["/playground", "API playground"], ["/docs", "Documentation"], ["/status", "API status"]]],
];

export const dynamic = "force-dynamic";

export default async function Console({ children }: { children: React.ReactNode }) {
  const current = await session();
  if (!current.token) redirect("/login");
  const profile = await me();
  if (!profile.ok) {
    if (profile.status === 401) redirect("/login");
    return <p className="alert">{profile.message}</p>;
  }
  const orgs = profile.data.organizations;
  const active = orgs.find((o) => o.id === current.org) ?? orgs[0];
  return (
    <div className="console">
      <aside>
        <form action={switchOrganization} className="orgswitch">
          <label>
            Organization
            <select name="org" defaultValue={active?.id}>
              {orgs.map((o) => <option key={o.id} value={o.id}>{`${o.name ?? o.id} (${o.role})`}</option>)}
            </select>
          </label>
          <button className="small">Switch</button>
        </form>
        <nav aria-label="Console">
          {NAV.map(([group, links]) => <div key={group} style={{ display: "contents" }}>
            <div className="group">{group}</div>
            {links.map(([href, text]) => <Link key={href} href={href}>{text}</Link>)}
          </div>)}
        </nav>
        <p className="muted small">{profile.data.user.email}</p>
        <form action={logout}><button className="link">Sign out</button></form>
      </aside>
      <div className="content">{children}</div>
    </div>
  );
}
