import Link from "next/link";

import { me, organization, session, usage } from "@/lib/api.ts";
import { EMPTY } from "@/lib/format.ts";

import { pendingVerification } from "../actions.ts";
import { AcceptInvitationForm, CreateOrganizationForm, VerifyForm } from "../forms.tsx";

export default async function Overview() {
  const [profile, current, pending] = await Promise.all([me(), session(), pendingVerification()]);
  if (!profile.ok) return <p className="alert">{profile.message}</p>;
  const org = profile.data.organizations.find((o) => o.id === current.org) ?? profile.data.organizations[0];
  if (!org) {
    return (
      <>
        <h1>No organization yet</h1>
        <div className="panel"><h2>Create one</h2><CreateOrganizationForm /></div>
        <div className="panel"><h2>Or join with an invitation</h2><AcceptInvitationForm /></div>
      </>
    );
  }
  const [detail, used] = await Promise.all([organization(org.id), usage(org.id)]);
  const quota = used.ok ? used.data.quota : null;
  const share = used.ok && quota ? Math.min(100, Math.floor((used.data.requests / quota) * 100)) : 0;
  return (
    <>
      <h1>{org.name ?? org.id}</h1>
      <p className="muted mono">{org.id} · your role: {org.role} · plan: {org.plan}</p>
      {!profile.data.user.email_verified ? (
        <div className="panel warnpanel">
          <h2>Verify your email</h2>
          <p className="muted">API keys can be created once your address is verified.</p>
          {pending ? <VerifyForm label="Verify now (development mode)" /> : <p className="muted">Use the link we sent you. Without email delivery, an operator verifies accounts.</p>}
        </div>
      ) : null}
      <div className="panel">
        <h2>This month</h2>
        {used.ok ? (
          <>
            <dl className="facts">
              <div className="fact"><dt>Requests</dt><dd>{used.data.requests.toLocaleString("en-US")}</dd></div>
              <div className="fact"><dt>Quota</dt><dd>{quota === null ? "Unlimited" : quota.toLocaleString("en-US")}</dd></div>
              <div className="fact"><dt>Remaining</dt><dd>{used.data.remaining === null ? EMPTY : used.data.remaining.toLocaleString("en-US")}</dd></div>
              <div className="fact"><dt>API keys allowed</dt><dd>{detail.ok ? detail.data.limits.max_api_keys : EMPTY}</dd></div>
            </dl>
            {quota ? <div className="bar" aria-label={`${share}% of quota used`}><span style={{ width: `${share}%` }} /></div> : null}
          </>
        ) : <p className="muted">{used.message}</p>}
      </div>
      <div className="panel">
        <h2>Get started</h2>
        <ol className="steps">
          <li><Link href="/app/keys">Create an API key</Link> with the role your process needs (agent, observer, manager…).</li>
          <li>Install an SDK: <code className="mono">pip install ./sdk/python</code> or the TypeScript package.</li>
          <li>Create a mission, record work and proofs, close it: follow the <Link href="/docs/quickstart">quickstart</Link>.</li>
          <li>Watch results in <Link href="/app/missions">Missions</Link>, or connect your agent through the MCP server.</li>
        </ol>
      </div>
    </>
  );
}
