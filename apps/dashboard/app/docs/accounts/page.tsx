import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = { title: "Accounts, keys & roles" };

export default function Accounts() {
  return <article className="doc">
    <p className="eyebrow">Get started</p><h1>Accounts, keys & roles</h1>
    <p className="lead">People sign in to the console with a session. Programs call the API with scoped keys. The two never mix.</p>
    <h2>Organizations and members</h2>
    <p>Each account owns or joins organizations. Switch organization from the console sidebar.</p>
    <div className="table-wrap"><table><thead><tr><th>Member role</th><th>Adds</th></tr></thead><tbody>
      <tr><td><b>viewer</b></td><td>Read the console: missions, products, usage</td></tr>
      <tr><td><b>developer</b></td><td>Create API keys, revoke its own, run manager actions from the console</td></tr>
      <tr><td><b>admin</b></td><td>Invite members, change roles, revoke any key, read the invoice preview</td></tr>
      <tr><td><b>owner</b></td><td>Change the plan. An organization always keeps at least one owner</td></tr>
    </tbody></table></div>
    <h2>API key roles</h2>
    <p>Key roles are <code>manager</code>, <code>agent</code>, <code>observer</code>, <code>reviewer</code> and <code>reader</code> (read only). The three main ones:</p>
    <div className="table-wrap"><table><thead><tr><th>Role</th><th>Can</th><th>Cannot</th></tr></thead><tbody>
      <tr><td><b>agent</b></td><td>Report work, read what is missing</td><td>Record proofs, change the contract, close the mission</td></tr>
      <tr><td><b>observer</b></td><td>Record independent evidence</td><td>Prepare or finalize decisions</td></tr>
      <tr><td><b>manager</b></td><td>Prepare criteria, start audits, finalize, run engines</td><td>Act as the observer of its own member's work</td></tr>
    </tbody></table></div>
    <p>A key also lists the products it may call. Keys are shown once at creation; AIS stores only their hash. Revocation takes effect on the next call.</p>
    <h2>The console is not a machine</h2>
    <p>Console sessions can run a small set of manager actions (create a mission, start an audit, record a failure…) with an explicit header. Verify, Audit, Sync, Independence and Topology require a machine key: use the <Link href="/playground">playground</Link> with your own key.</p>
    <p><Link href="/app/keys" className="button secondary">Manage keys</Link></p>
  </article>;
}
