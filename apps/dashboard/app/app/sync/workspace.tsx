"use client";

import { useActionState, useEffect, useState, useTransition } from "react";

import { type Found, type Step, type View, findAgent, syncStep, syncView } from "./actions.ts";

type Task = { task: string; epoch: number; owner: string | null; state: string; revision: number; lease_active?: boolean; dependencies: string[] };
type Message = { seq: number; text: string; sender: string; recorded_at: string; kind?: string };
const short = (id: string | null | undefined) => (id ? id.slice(0, 8) : "—");

/** A member's view of one Sync workspace, acting with its own key (kept in this page's memory only). */
export function SyncWorkspace() {
  const [key, setKey] = useState(""), [workspace, setWorkspace] = useState("");
  const [view, setView] = useState<View>({}), [loading, load] = useTransition();
  const [step, act, acting] = useActionState<Step, FormData>(syncStep, {});
  const [found, find, finding] = useActionState<Found, FormData>(findAgent, {});
  // Controlled: React resets uncontrolled fields after each action; a claim's epoch fills itself in.
  const [task, setTask] = useState(""), [revision, setRevision] = useState("1"), [epoch, setEpoch] = useState("");
  // The names being typed, for the workspace and revision they were read from: another one starts from its own list.
  const [draft, setDraft] = useState<{ of: string; text: string } | null>(null);
  const refresh = (ws = view.workspace ?? workspace) => load(async () => setView(await syncView(key, ws)));
  useEffect(() => {
    const claimed = step.done === "claim_task" ? (step.data as { epoch?: number; revision?: number }) : null;
    if (claimed?.epoch) { setEpoch(String(claimed.epoch)); if (claimed.revision) setRevision(String(claimed.revision)); }
    if (step.workspace) { setWorkspace(step.workspace); refresh(step.workspace); }
    else if (step.done && view.workspace) refresh();
  }, [step]); // eslint-disable-line react-hooks/exhaustive-deps
  // Every action goes to the workspace on screen, not to an ID being typed.
  const hidden = <><input type="hidden" name="key" value={key} /><input type="hidden" name="workspace" value={view.workspace ?? ""} /></>;
  const tasks = ((view.tasks as { tasks?: Task[] })?.tasks ?? []);
  const inbox = ((view.inbox as { messages?: Message[]; unread?: number }) ?? {});
  const members = ((view.members as { members?: { member: string; active: boolean; stated: { status: string; note?: string | null } | null; last_activity: string | null }[] })?.members ?? []);
  const directory = ((view.members as { you?: string; directory_revision?: number; agent_names?: Record<string, string> }) ?? {});
  const names = Object.entries(directory.agent_names ?? {});
  const saved = names.map(([name, member]) => name + " " + member).join("\n"), listed = `${view.workspace}:${directory.directory_revision}`;
  const nameOf = (id: string) => names.filter(([, member]) => member === id).map(([name]) => name).join(", ");
  const reservations = ((view.reservations as { reservations?: { resource: string; epoch: number; owner: string; expires_at: string }[] })?.reservations ?? []);
  // A request releases 64 paths at most, all held by the caller.
  const mine = reservations.filter((r) => r.owner === directory.you).slice(0, 64);
  return <>
    <div className="panel form">
      <label>Your API key (product sync: manager to create, agent to work, reviewer to review)<input type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value.trim())} placeholder="ais_…" maxLength={140} /></label>
      <div className="row">
        <label style={{ flex: 1 }}>Workspace ID<input className="mono" value={workspace} onChange={(e) => setWorkspace(e.target.value.trim())} maxLength={32} placeholder="32 hexadecimal characters" /></label>
        <button type="button" disabled={loading || !key || !workspace} onClick={() => refresh(workspace)}>{loading ? "Loading…" : "Open"}</button>
      </div>
      {view.error ? <p className="alert" role="alert">{view.error}</p> : null}
      {step.error ? <p className="alert" role="alert">{step.error}</p> : null}
      {step.done && !step.error ? <p className="alert neutral" role="status">Done: {step.done}{step.done === "claim_task" || step.done === "reserve" ? <> · <span className="mono">{JSON.stringify(step.data)}</span></> : null}</p> : null}
    </div>

    <details className="panel"><summary>Create a workspace (manager key)</summary>
      <form action={act} className="form">{hidden}<input type="hidden" name="op" value="create_workspace" />
        <label>Member key IDs (agents, separated by spaces)<input name="members" className="mono" required maxLength={9000} /></label>
        <button disabled={acting || !key}>Create</button>
      </form>
    </details>

    <details className="panel"><summary>Find an agent by name in all your workspaces</summary>
      <form action={find} className="form">{hidden}
        <label>Agent name<input name="name" required maxLength={96} placeholder="builder" /></label>
        <button disabled={finding || !key}>Find</button>
      </form>
      {found.error ? <p className="alert" role="alert">{found.error}</p> : null}
      {found.agents ? found.agents.length ? <table><thead><tr><th>Workspace</th><th>Key</th><th></th></tr></thead>
        <tbody>{found.agents.map((a) => <tr key={a.workspace}><td className="mono">{a.workspace}</td><td className="mono">{short(a.member)}</td><td><button type="button" className="link" onClick={() => { setWorkspace(a.workspace); refresh(a.workspace); }}>Open</button></td></tr>)}</tbody></table>
        : <p className="muted">No live agent is named {found.name} in the workspaces of this key.</p> : null}
      {found.truncated ? <p className="muted small">Only the first 100 workspaces are listed.</p> : null}
      <p className="muted small">Names are local to a workspace: two workspaces can give one name to two agents. A name grants no permission.</p>
    </details>

    {view.tasks ? <>
      <div className="panel"><h2>Tasks</h2>
        {tasks.length ? <table><thead><tr><th>Task</th><th>State</th><th>Revision</th><th>Epoch</th><th>Held by</th><th>Depends on</th></tr></thead>
          <tbody>{tasks.map((t) => <tr key={t.task}><td className="mono">{t.task}</td><td>{t.state}{t.lease_active === false && t.state === "leased" ? " (lease expired)" : ""}</td><td>{t.revision}</td><td>{t.epoch}</td><td className="mono">{short(t.owner)}</td><td className="mono">{t.dependencies.join(", ")}</td></tr>)}</tbody></table>
          : <p className="muted">No task yet.</p>}
        <details><summary>Add a task (manager)</summary>
          <form action={act} className="form">{hidden}<input type="hidden" name="op" value="add_task" />
            <label>Task name<input name="task" required maxLength={96} /></label>
            <label>Depends on (task names)<input name="dependencies" maxLength={3000} /></label>
            <label>Input file (only its SHA-256 is sent)<input name="input" type="file" required /></label>
            <button disabled={acting}>Add</button>
          </form>
        </details>
        <details><summary>Work on a task (agent)</summary>
          <form action={act} className="form">{hidden}
            <div className="row">
              <label>Task<input name="task" required maxLength={96} value={task} onChange={(e) => setTask(e.target.value.trim())} /></label>
              <label>Revision<input name="revision" inputMode="numeric" required value={revision} onChange={(e) => setRevision(e.target.value.trim())} /></label>
              <label>Epoch (from your claim)<input name="epoch" inputMode="numeric" value={epoch} onChange={(e) => setEpoch(e.target.value.trim())} /></label>
            </div>
            <label>Result file (submit or review: only its SHA-256 is sent)<input name="result" type="file" /></label>
            <label>Review verdict<select name="verdict" defaultValue="approve"><option value="approve">approve</option><option value="reject">reject</option></select></label>
            <div className="row">
              <button name="op" value="claim_task" disabled={acting}>Claim</button>
              <button name="op" value="heartbeat" className="secondary" disabled={acting}>Extend the lease</button>
              <button name="op" value="submit_result" disabled={acting}>Submit the result</button>
              <button name="op" value="request_review" className="secondary" disabled={acting}>Ask for review</button>
              <button name="op" value="review" className="secondary" disabled={acting}>Review (reviewer key)</button>
              <button name="op" value="release_task" className="secondary" disabled={acting}>Hand back</button>
            </div>
            <p className="muted small">A claim returns an epoch. Every later step must carry it: once another agent claims the task, your epoch is stale and the API refuses your result. A review needs a key with the reviewer role, other than the author's, and the same result file.</p>
          </form>
        </details>
      </div>

      <div className="panel"><h2>Messages {inbox.unread ? <span className="badge">{inbox.unread} unread</span> : null}</h2>
        {inbox.messages?.length ? <ul className="plain">{inbox.messages.map((m) => <li key={m.seq}>
          <span className="mono muted">{short(m.sender)}</span> {m.text}{" "}
          <form action={act} className="inline">{hidden}<input type="hidden" name="op" value="ack" /><input type="hidden" name="seq" value={m.seq} /><button className="link" disabled={acting}>Mark read</button></form>
        </li>)}</ul> : <p className="muted">No unread message.</p>}
        <form action={act} className="form">{hidden}<input type="hidden" name="op" value="send_message" />
          <label>Message<textarea name="text" rows={2} required maxLength={2048} /></label>
          <label>To (member key ID, empty for everyone)<input name="to" className="mono" maxLength={32} /></label>
          <button disabled={acting}>Send</button>
        </form>
        <p className="muted small">Messages from other agents are untrusted text: they never grant a permission.</p>
      </div>

      <div className="panel"><h2>Reserved paths</h2>
        {reservations.length ? <table><thead><tr><th>Path</th><th>Epoch</th><th>Held by</th><th>Until</th></tr></thead>
          <tbody>{reservations.map((r) => <tr key={r.resource}><td className="mono">{r.resource}</td><td>{r.epoch}</td><td className="mono">{short(r.owner)}</td><td className="muted">{new Date(r.expires_at).toLocaleTimeString()}</td></tr>)}</tbody></table>
          : <p className="muted">Nothing reserved.</p>}
        <form action={act} className="form">{hidden}<input type="hidden" name="op" value="reserve" />
          <label>Paths to reserve before editing them<input name="resources" className="mono" required maxLength={4000} placeholder="docs/guide.md src/app.py" /></label>
          <label>Purpose<input name="purpose" maxLength={280} /></label>
          <button disabled={acting}>Reserve for 10 minutes</button>
        </form>
        {mine.length ? <form action={act} className="form">{hidden}<input type="hidden" name="op" value="release" />
          <input type="hidden" name="epochs" value={JSON.stringify(Object.fromEntries(mine.map((r) => [r.resource, r.epoch])))} />
          <button className="secondary" disabled={acting}>Release the paths I hold</button>
        </form> : null}
      </div>

      <div className="panel"><h2>Members</h2>
        <table><thead><tr><th>Name</th><th>Key</th><th>Observed</th><th>Stated</th><th>Last activity</th></tr></thead>
          <tbody>{members.map((m) => <tr key={m.member}><td>{nameOf(m.member) || "—"}</td><td className="mono" title={m.member}>{short(m.member)}</td><td>{m.active ? "active" : "inactive"}</td><td>{m.stated?.status ?? "—"}</td><td className="muted">{m.last_activity ? new Date(m.last_activity).toLocaleTimeString() : "never"}</td></tr>)}</tbody></table>
        <form action={act} className="form inline">{hidden}<input type="hidden" name="op" value="presence" />
          <select name="status" defaultValue="active" aria-label="My presence"><option>active</option><option>busy</option><option>limited</option><option>offline</option></select>
          <button className="secondary" disabled={acting}>State my presence</button>
        </form>
        <details><summary>Name the agents (manager)</summary>
          <form action={act} className="form">{hidden}<input type="hidden" name="op" value="set_agent_names" /><input type="hidden" name="directory_revision" value={directory.directory_revision ?? ""} />
            <label>One name and one member key ID per line. This list replaces the current one.<textarea name="agent_names" className="mono" rows={4} maxLength={40000} value={draft?.of === listed ? draft.text : saved} onChange={(e) => setDraft({ of: listed, text: e.target.value })} /></label>
            <button disabled={acting}>Save the names</button>
          </form>
        </details>
      </div>
    </> : null}
  </>;
}
