import { apiKeys, me, organization, session } from "@/lib/api.ts";
import { dateTime } from "@/lib/format.ts";

import { CreateKeyForm, RevokeKeyForm } from "../../forms.tsx";

export default async function Keys() {
  const [profile, current] = await Promise.all([me(), session()]);
  if (!profile.ok) return <p className="alert">{profile.message}</p>;
  const org = profile.data.organizations.find((o) => o.id === current.org) ?? profile.data.organizations[0];
  if (!org) return <p className="alert neutral">Create or join an organization first.</p>;
  const [keys, detail] = await Promise.all([apiKeys(org.id), organization(org.id)]);
  const canCreate = org.role !== "viewer";
  return (
    <>
      <h1>API keys</h1>
      <p className="muted">
        One key per process and role. A key is shown once at creation; only its SHA-256 digest is stored.
        Agents should hold <span className="mono">agent</span> keys, verifiers <span className="mono">observer</span> keys:
        an agent can never attest its own work.
      </p>
      {canCreate && detail.ok ? (
        <div className="panel">
          <h2>New key</h2>
          {profile.data.user.email_verified ? <CreateKeyForm modules={detail.data.limits.modules} /> : <p className="muted">Verify your email first (Overview).</p>}
        </div>
      ) : null}
      <div className="panel">
        <h2>Keys of {org.name ?? org.id}</h2>
        {!keys.ok ? <p className="alert">{keys.message}</p> : keys.data.length === 0 ? <p className="muted">No key yet.</p> : (
          <table>
            <thead><tr><th>Name</th><th>Role</th><th>Products</th><th>Created</th><th>Status</th><th /></tr></thead>
            <tbody>
              {keys.data.map((k) => (
                <tr key={k.id}>
                  <td>{k.name ?? "—"}<div className="muted mono">{k.id}</div></td>
                  <td className="mono">{k.role}</td>
                  <td className="mono">{k.modules.join(", ")}</td>
                  <td className="muted">{dateTime(k.created_at)}</td>
                  <td>{k.revoked ? <span className="badge bad">Revoked</span> : <span className="badge ok">Active</span>}</td>
                  <td>
                    {!k.revoked && canCreate && (k.created_by === profile.data.user.id || org.role === "owner" || org.role === "admin") ? (
                      <RevokeKeyForm id={k.id} name={k.name ?? k.id} />
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </>
  );
}
