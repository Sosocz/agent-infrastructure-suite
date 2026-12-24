"use client";

import { useActionState, useState } from "react";

import {
  type FormState,
  acceptInvitation,
  createKey,
  createKnowledge,
  createMission,
  createOrganization,
  invite,
  login,
  recordFailure,
  registerDataset,
  revokeKey,
  signup,
  verifyEmail,
  exportTransfer,
  checkTransfer,
  type TransferCheck,
} from "./actions.ts";

function Feedback({ state }: { state: FormState }) {
  if (!state) return null;
  return (
    <>
      {state.error ? <div className="alert" role="alert">{state.error}</div> : null}
      {state.info ? <div className="alert neutral" role="status">{state.info}</div> : null}
      {state.secret ? (
        <div className="secret">
          <strong>Copy it now: it will not be shown again.</strong>
          <code className="mono">{state.secret}</code>
          <CopySecret value={state.secret} />
        </div>
      ) : null}
    </>
  );
}

function CopySecret({ value }: { value: string }) {
  const [message, setMessage] = useState("");
  return <><button type="button" className="secondary" onClick={async () => {
    try { await navigator.clipboard.writeText(value); setMessage("Copied."); }
    catch { setMessage("Select and copy the value above."); }
  }}>Copy secret</button><span role="status">{message}</span></>;
}

/** Revocation cannot be undone: the button stays off until the box is ticked. */
export function RevokeKeyForm({ id, name }: { id: string; name: string }) {
  const [state, action, pending] = useActionState(revokeKey, undefined);
  const [sure, setSure] = useState(false);
  return <form action={action}><input type="hidden" name="id" value={id} />
    <label className="check"><input type="checkbox" name="confirm" checked={sure} onChange={e => setSure(e.target.checked)} /> Cannot be undone</label>{" "}
    <button className="link danger" disabled={pending || !sure} aria-label={"Revoke " + name}>{pending ? "Revoking…" : "Revoke"}</button>
    <Feedback state={state} />
  </form>;
}

export function SignupForm() {
  const [state, action, pending] = useActionState(signup, undefined);
  return (
    <form action={action} className="form">
      <label>Work email<input name="email" type="email" autoComplete="email" required maxLength={320} /></label>
      <label>Password<input name="password" type="password" autoComplete="new-password" required minLength={12} maxLength={256} /></label>
      <label>Organization name<input name="organization" required maxLength={100} /></label>
      <button disabled={pending}>{pending ? "Creating…" : "Create account"}</button>
      <Feedback state={state} />
    </form>
  );
}

export function LoginForm() {
  const [state, action, pending] = useActionState(login, undefined);
  return (
    <form action={action} className="form">
      <label>Email<input name="email" type="email" autoComplete="email" required /></label>
      <label>Password<input name="password" type="password" autoComplete="current-password" required /></label>
      <button disabled={pending}>{pending ? "Signing in…" : "Sign in"}</button>
      <Feedback state={state} />
    </form>
  );
}

export function VerifyForm({ token, label = "Verify my email" }: { token?: string; label?: string }) {
  const [state, action, pending] = useActionState(verifyEmail, undefined);
  return (
    <form action={action} className="inline">
      {token ? <input type="hidden" name="token" value={token} /> : null}
      {state?.info ? null : <button disabled={pending}>{label}</button>}
      <Feedback state={state} />
    </form>
  );
}

const ROLES: [string, string][] = [
  ["agent", "Agent: records the work it claims"],
  ["observer", "Observer: records proofs and costs"],
  ["reviewer", "Reviewer: records human reviews"],
  ["manager", "Manager: creates missions and contracts"],
  ["reader", "Reader: read-only"],
];

export function CreateKeyForm({ modules }: { modules: string[] }) {
  const [state, action, pending] = useActionState(createKey, undefined);
  const [selected, setSelected] = useState<string[]>([]);
  return (
    <form action={action} className="form">
      <label>Name<input name="name" required maxLength={100} placeholder="ci-agent" /></label>
      <label>
        Role
        <select name="role" defaultValue="agent">
          {ROLES.map(([value, text]) => <option key={value} value={value}>{text}</option>)}
        </select>
      </label>
      <fieldset>
        <legend>Products</legend>
        <label>Scope preset
          <select defaultValue="" onChange={event => {
            const scopes = event.target.value ? event.target.value.split(",") : [];
            setSelected(scopes.filter(scope => modules.includes(scope)));
          }}>
            <option value="">Choose scopes individually</option>
            {[["verify", "Agent Verify"], ["audit", "Agent Audit"], ["transfers", "Agent Transfer"],
              ["independence", "Agent Independence"], ["topology", "Agent Topology"], ["sync", "Agent Sync"],
              ["coverage,contracts,economics", "Historical mission workflow"]].filter(([scope]) =>
                scope.split(",").every(value => modules.includes(value))).map(([scope, title]) =>
                  <option value={scope} key={scope}>{title}</option>)}
          </select>
        </label>
        {modules.map((m) => (
          <label key={m} className="check"><input type="checkbox" name="modules" value={m} checked={selected.includes(m)}
            onChange={event => setSelected(current => event.target.checked ? [...current, m] : current.filter(value => value !== m))} />{m}</label>
        ))}
      </fieldset>
      <p className="muted">Choose only the scopes required by this process. Independence and Topology calculations require a manager role. Verification observations require an observer role.</p>
      <button disabled={pending}>{pending ? "Creating…" : "Create API key"}</button>
      <Feedback state={state} />
    </form>
  );
}

export function InviteForm({ owner }: { owner: boolean }) {
  const [state, action, pending] = useActionState(invite, undefined);
  return (
    <form action={action} className="form">
      <label>Email<input name="email" type="email" required /></label>
      <label>
        Role
        <select name="role" defaultValue="developer">
          <option value="viewer">Viewer: reads everything</option>
          <option value="developer">Developer: manages own API keys</option>
          <option value="admin">Admin: members and all keys</option>
          {owner && <option value="owner">Owner: plan and ownership</option>}
        </select>
      </label>
      <button disabled={pending}>Invite</button>
      <Feedback state={state} />
    </form>
  );
}

export function AcceptInvitationForm() {
  const [state, action, pending] = useActionState(acceptInvitation, undefined);
  return (
    <form action={action} className="form">
      <label>Invitation code<input name="token" required minLength={16} /></label>
      <button disabled={pending}>Join organization</button>
      <Feedback state={state} />
    </form>
  );
}

export function CreateOrganizationForm() {
  const [state, action, pending] = useActionState(createOrganization, undefined);
  return (
    <form action={action} className="form">
      <label>Name<input name="name" required maxLength={100} /></label>
      <button disabled={pending}>Create organization</button>
      <Feedback state={state} />
    </form>
  );
}

export function CreateMissionForm() {
  const [state, action, pending] = useActionState(createMission, undefined);
  const v = state?.values ?? {};
  return (
    <form action={action} className="form">
      <label>Mission name<input name="name" defaultValue={v.name} required maxLength={100} placeholder="March invoices" /></label>
      <label>
        Items, one per line (optional weight after a comma)
        <textarea name="items" defaultValue={v.items} required rows={8} placeholder={"invoice-001\ninvoice-002, 3"} />
      </label>
      <label>
        Critical items, one per line (each must be proved individually)
        <textarea name="critical" defaultValue={v.critical} rows={3} />
      </label>
      <fieldset>
        <legend>Contract (fixed now, cannot change later)</legend>
        <label>Minimum coverage (0 to 1)<input name="minimum_coverage" defaultValue={v.minimum_coverage ?? "1"} pattern="^(0(\.\d{1,9})?|1(\.0{1,9})?)$" /></label>
        <label>Budget in EUR (optional)<input name="max_cost" defaultValue={v.max_cost} inputMode="decimal" placeholder="50.00" /></label>
        <label>Deadline in hours from now (optional)<input name="deadline_hours" defaultValue={v.deadline_hours} inputMode="numeric" /></label>
        <label className="check"><input type="checkbox" name="human_review" defaultChecked={v.human_review === "on"} /> Require a human review</label>
      </fieldset>
      <fieldset>
        <legend>Certification</legend>
        <label className="check"><input type="radio" name="mode" value="exhaustive" defaultChecked={v.mode !== "statistical"} /> Exhaustive: every item needs its own proof (exact)</label>
        <label className="check"><input type="radio" name="mode" value="statistical" defaultChecked={v.mode === "statistical"} /> Statistical: check a committed random sample</label>
        <label>Risk limit (statistical only, at most 0.2)<input name="risk_limit" defaultValue={v.risk_limit ?? "0.05"} /></label>
        <label className="check">
          <input type="checkbox" name="consent" defaultChecked={v.consent === "on"} /> I authorize sampling before work begins.
          If coverage falls short, the chance that this audit certifies it anyway is at most the risk limit
          under the sampling assumptions. Each critical item still requires individual proof.
        </label>
      </fieldset>
      <button disabled={pending}>{pending ? "Creating…" : "Create mission and contract"}</button>
      <Feedback state={state} />
    </form>
  );
}

export function FailureForm() {
  const [state, action, pending] = useActionState(recordFailure, undefined);
  return (
    <form action={action} className="form">
      {["task", "environment", "model", "method", "cause"].map((f) => (
        <label key={f}>{f[0].toUpperCase() + f.slice(1)}<input name={f} required maxLength={f === "task" || f === "cause" ? 512 : 128} /></label>
      ))}
      <button disabled={pending}>{pending ? "Recording…" : "Record failure"}</button>
      <Feedback state={state} />
    </form>
  );
}

export function DatasetForm() {
  const [state, action, pending] = useActionState(registerDataset, undefined);
  return (
    <form action={action} className="form">
      <label>File (up to 4 MiB, fingerprinted by the server)<input name="file" type="file" required /></label>
      <label>Source<input name="source" required maxLength={128} placeholder="crm-export" /></label>
      <label>Licence (SPDX identifier)<input name="license" required maxLength={256} placeholder="MIT" /></label>
      <label className="check"><input type="checkbox" name="personal_data" /> Contains personal data</label>
      <button disabled={pending}>{pending ? "Registering…" : "Register dataset"}</button>
      <Feedback state={state} />
    </form>
  );
}

export function KnowledgeForm() {
  const [state, action, pending] = useActionState(createKnowledge, undefined);
  return (
    <form action={action} className="form">
      <label>Source<input name="source" required maxLength={128} placeholder="pricing-page" /></label>
      <label>Version<input name="version" required maxLength={128} placeholder="2026-12-15" /></label>
      <label>Time to live (hours)<input name="ttl_hours" required inputMode="numeric" defaultValue="24" /></label>
      <button disabled={pending}>{pending ? "Saving…" : "Track source"}</button>
      <Feedback state={state} />
    </form>
  );
}

export function TransferForm() {
  const [state, action, pending] = useActionState(exportTransfer, undefined);
  return (
    <form action={action} className="form">
      <label>Goal<input name="goal" required maxLength={512} placeholder="Publish the quarterly report" /></label>
      <label>Tasks, one per line: <span className="mono">task: parent other</span>
        <textarea name="tasks" className="mono" rows={5} required maxLength={20000} defaultValue={"extract:\nclean: extract\nreport: clean"} /></label>
      <label>Artifacts of the completed tasks (file name without extension = task ID, 4 MB in all)<input name="artifacts" type="file" multiple /></label>
      <p className="muted small">The portal computes each file&apos;s SHA-256 and sends only the digests. The API recomputes which tasks are ready and which results the next agent needs.</p>
      <button disabled={pending}>{pending ? "Exporting…" : "Export the transfer"}</button>
      <Feedback state={state} />
    </form>
  );
}

export function TransferCheckForm({ id, required }: { id: string; required: string[] }) {
  const [state, action, pending] = useActionState<TransferCheck, FormData>(checkTransfer, {});
  return (
    <form action={action} className="form">
      <input type="hidden" name="id" value={id} />
      <label>The artifacts you received: {required.length ? <span className="mono">{required.join(", ")}</span> : "none needed"}
        <input name="artifacts" type="file" multiple required={required.length > 0} /></label>
      <p className="muted small">The files are sent to the API, which recomputes every digest. Only matching artifacts can be reused.</p>
      <button disabled={pending}>{pending ? "Checking…" : "Check what I received"}</button>
      {state?.mismatch ? <div className="alert" role="alert">{state.mismatch}</div> : null}
      {state?.reusable ? <div className="alert neutral" role="status">Reusable without redoing: <span className="mono">{state.reusable.join(", ") || "none"}</span></div> : null}
      <Feedback state={state} />
    </form>
  );
}
