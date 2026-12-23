import { me, members, session } from "@/lib/api.ts";
import { dateTime } from "@/lib/format.ts";

import { changeRole } from "../../actions.ts";
import { AcceptInvitationForm, CreateOrganizationForm, InviteForm } from "../../forms.tsx";

export default async function Members({ searchParams }: { searchParams: Promise<{ failed?: string }> }) {
  const [profile, current] = await Promise.all([me(), session()]);
  if (!profile.ok) return <p className="alert">{profile.message}</p>;
  const org = profile.data.organizations.find((o) => o.id === current.org) ?? profile.data.organizations[0];
  if (!org) return <p className="alert neutral">Create or join an organization first.</p>;
  const list = await members(org.id);
  const admin = org.role === "admin" || org.role === "owner";
  return (
    <>
      <h1>Members</h1>
      {(await searchParams).failed && <p className="alert" role="alert">The role change failed. Check your permissions and keep at least one owner.</p>}
      <p className="muted">Viewers read; developers manage their own API keys; admins manage members and all keys; owners manage the plan.</p>
      <div className="panel">
        {!list.ok ? <p className="alert">{list.message}</p> : (
          <table>
            <thead><tr><th>Email</th><th>Role</th><th>Since</th>{admin ? <th>Change role</th> : null}</tr></thead>
            <tbody>
              {list.data.map((m) => (
                <tr key={m.user_id}>
                  <td>{m.email}</td>
                  <td className="mono">{m.role}</td>
                  <td className="muted">{dateTime(m.created_at)}</td>
                  {admin && (org.role === "owner" || m.role !== "owner") ? (
                    <td>
                      <form action={changeRole} className="inline">
                        <input type="hidden" name="user" value={m.user_id} />
                        <select aria-label={"Role for " + m.email} name="role" defaultValue={m.role}>
                          {["viewer", "developer", "admin", ...(org.role === "owner" ? ["owner"] : [])].map((r) => <option key={r} value={r}>{r}</option>)}
                        </select>
                        <button className="small">Apply</button>
                      </form>
                    </td>
                  ) : null}
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {admin ? <div className="panel"><h2>Invite someone</h2><InviteForm owner={org.role === "owner"} /></div> : null}
      <div className="panel"><h2>Join another organization</h2><AcceptInvitationForm /></div>
      <div className="panel"><h2>Create another organization</h2><CreateOrganizationForm /></div>
    </>
  );
}
