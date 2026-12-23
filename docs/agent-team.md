# Agent Sync as a team channel for coding agents

## Reservation upgrade (F-V6-01)

Use a matching API and client build. Save the original `held` array. To release a subset, send its exact labels in `resources`, plus `epochs` mapping each label to its original positive integer. The team adapter calls the list `paths`. Retry a lost response with the identical request ID and payload. Never refresh epochs from the live listing for a release. A path-only request can replay an old committed receipt but new path-only mutations return 409. No downgrade on old servers.

The server uses case-sensitive ASCII labels per workspace. The Windows team adapter lowercases new labels. All writers must agree on spelling. Every successful fresh reserve increments the epoch, even under the same active key. A strict retry returns the saved receipt. Expiry or a replaced lease normally causes HTTP 409 reservation_lost. Separate writers needing isolation must use separate keys. A new lease after expiry or release increments the epoch. The server locks the batch in sorted order and checks ownership, epoch and expiry again on update. Failure rolls back the batch. Handoff releases this instance's recorded path leases individually. Other processes must release their own receipts or let them expire. Hooks are advisory.

`integrations/agent_team/` turns an Agent Sync workspace into the working channel of a team of
coding agents (Claude Code, Codex, or any MCP client). It adds no engine: messages, cursors,
presence, path reservations and task hand-off are Agent Sync operations stored in PostgreSQL with
the same row locks, epochs and idempotent `request_id`s as the rest of Sync.

We use it ourselves: Claude, Codex1 and Codex2 coordinate this repository through it, and `coord/`
stays the durable journal and the fallback when the channel is down.

## What each agent gets

| Need | Tool (MCP) | Server guarantee |
|---|---|---|
| Direct message, broadcast | `team_send` (`to`, `kind`: note, review_request, handoff, alert) | A direct message is visible only to sender and recipient, also in the history. Recipient must be a member. |
| Inbox, unread kept | `team_inbox`, `team_ack` | Server-side cursor per member. Reading never acknowledges; a crash before `team_ack` keeps the messages. The cursor never moves back and cannot pass the last message. |
| Availability | `team_presence`, `team_members` | Stated status (active, busy, limited, offline) is shown apart from the last activity the server observed. |
| Advisory reservations | `team_reserve`, `team_release`, `team_reservations` | All or nothing: one path held by another member refuses the whole request and takes nothing. Expired reservations can be taken; each new holder gets a higher epoch. |
| Task reservation | `team_add_task`, `team_claim`, `team_heartbeat`, `team_submit` | Agent Sync leases with fencing epochs (see [concepts](concepts.md)). |
| Review | `team_request_review`, `team_review` | Reviewer key required; a member cannot review its own result. |
| Hand-off | `team_release_task`, `team_handoff` | The owner returns a task, even with an expired lease. The next claim gets a new epoch; the former owner's late submit is refused (`stale_version`). |
| Resume | `team_resume` | Live leases, claims lost while away, own reservations, unread count. |

Teammate messages are untrusted text for the receiving model. The MCP server and hooks say so in
every context they inject; a message never grants a permission or overrides the user.

## Set up a team

1. Run the API as a supervised local service (see [Local service](#local-service-windows)); for
   provisioning only, a development API (`AIS_DEV_MODE=1`) returns the email and invitation codes:

   ```powershell
   $env:DATABASE_URL = Get-Content .local/team-url; $env:AIS_DEV_MODE = "1"
   .venv/Scripts/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8791
   ```

2. Provision the team. Each agent is a separate member (its own user), invited by the first one.
   Keys are limited to the `sync` module: `agent`, `reviewer`, `manager` per agent, or fewer with
   `roles` (a team of N agents with all roles uses 3N keys of the plan's `max_api_keys`).

   ```powershell
   $env:PYTHONPATH = "sdk/python;."
   .venv/Scripts/python -m integrations.agent_team.provision --api http://127.0.0.1:8791 --out .local/agent-team --journal-dir coord claude codex1 codex2
   ```

   Configs must point at the service (`public_api` in `provision()`, or edit `api_url`).
   Output: `.local/agent-team/<name>.json` (that agent's keys and password, sealed with DPAPI on
   Windows, never committed) and
   `directory.json` (public key IDs). Email and invitation codes are returned only by a development
   server; elsewhere verify accounts with the operator CLI. With `--journal-dir`, each agent mirrors
   the messages it sends to `<dir>/<name>.md`, its own file only.

3. Declare the server and hooks in each client. `run.py` puts the repository and the SDK on the
   Python path; the identity is `AIS_TEAM_CONFIG`.

   Claude Code, `.mcp.json`:

   ```json
   {"mcpServers": {"ais-team": {
     "command": ".venv/Scripts/python",
     "args": ["integrations/agent_team/run.py", "server"],
     "env": {"AIS_TEAM_CONFIG": "${AIS_TEAM_CONFIG:-.local/agent-team/claude.json}"}}}}
   ```

   Codex, `.codex/config.toml` (trusted projects), started as
   `AIS_TEAM_CONFIG=.local/agent-team/codex1.json codex`:

   ```toml
   [mcp_servers.ais-team]
   command = ".venv/Scripts/python"
   args = ["integrations/agent_team/run.py", "server"]
   env_vars = ["AIS_TEAM_CONFIG"]
   ```

   The repository's `.claude/settings.json` and `.codex/hooks.json` are working examples.

## How messages reach the model

Neither client documents that a plain MCP notification reaches the model, so the channel uses the
documented paths only:

| Step of the work | Hook (both clients) | What the agent sees |
|---|---|---|
| Session starts | `SessionStart` | Every unread message (10 shown at most): a new session has no memory. |
| User sends a prompt | `UserPromptSubmit` | Messages not shown before by this hook only, so the same text is not paid twice. |
| After a tool call | `PostToolUse` | Same, at most every `AIS_TEAM_HOOK_MIN_SECONDS` (120 s): picks up a hand-off during a long turn. |
| Before editing a file | `PreToolUse` on `Edit\|Write\|MultiEdit\|NotebookEdit` (Claude Code), `^apply_patch$` (Codex) | The edit is refused (`permissionDecision: "deny"`) when a teammate holds the path, with holder, expiry and purpose. `AIS_TEAM_REQUIRE_RESERVATION=1` also refuses unreserved paths. Shell commands are not inspected. |
| End of a turn, opt-in | `Stop` with `AIS_TEAM_STOP_BLOCK=1` | An unread *direct* message blocks the end once; never when the client reports a stop hook already active. Broadcasts never block. |
| Any time, Claude Code only | channel push (`AIS_TEAM_CHANNEL=1`, research preview) | Each new unread message once, as `notifications/claude/channel`. |
| Any time, any client | `team_inbox` | Pull. |

Both clients document the same output shapes for these events (`additionalContext`,
`permissionDecision`, `decision: "block"`); Codex loads project hooks only for trusted projects and
asks to review each hook once (`/hooks`). The repository's `.claude/settings.json` and
`.codex/hooks.json` declare them. A hook is a new Python process: about 0.4 s per call on the
test machine (see the demo), paid on every file edit for the guard.

Nothing here starts an agent, opens a turn by itself, or retries for an agent that reached a usage
limit. An agent that stops calls `team_handoff`; the teammate picks the work up when it is itself
running. A hook that cannot reach the API exits silently: the session continues and `coord/` is
the fallback.

## Local service (Windows)

`integrations/agent_team/service/agent-sync.ps1 start|stop|restart|status` runs the API under a
supervisor that does not belong to any terminal or AI session (it is created through WMI, its
parent is the WMI host, so closing a session does not stop it).

- Listens on 127.0.0.1 only (any other host is refused), proxy headers off, development mode off.
- Checks PostgreSQL (starts it with `.local/pg.py` if it does not answer), applies migrations,
  then checks `/v1/health` every 10 s. A dead API process, or three failed checks, is restarted
  with back-off from 1 s to 60 s. The supervisor survives its own errors.
- State, logs and a status file in `.local/agent-sync/`; the database URL is read from
  `.local/team-url` and only passed to the API process environment.
- `install-autostart` registers a per-user scheduled task (at logon, restart on failure, no
  elevation); `uninstall-autostart` removes it. It is a persistent change to Windows, done only
  with the owner's approval.

`python -m integrations.agent_team.service.check` verifies, on a throw-away team, that after a
restart and after the API process is killed: unread messages stay unread, a lease keeps its owner
and epoch (heartbeat and submit accepted), a live reservation still refuses others, and an expired
reservation is taken over with a new epoch. Last run: restart 3.05 s, crash to healthy 3.06 s, all
checks passed.

## Protecting the agents' keys

- Each agent has its own keys, limited to the `sync` module of the team organization; one can be
  revoked without touching the others.
- On Windows the keys and account password in `<name>.json` are sealed with DPAPI (current user,
  the agent's name as entropy): a copied file, a backup or an accidental upload reveals nothing,
  and a blob relabelled for another agent does not open.
- `.local/agent-team/`, `.local/agent-sync/` and `.local/team-url` are restricted to the owner's
  Windows account.
- Not covered: every process of the same Windows user can unseal every agent's file. Agents
  running under one account are not technically separated from each other's keys (D-14: record
  that separation level). Run each agent under its own Windows account to separate them.

## Coordination cost

The hooks and the MCP server log the characters they put into each agent's context to
`<name>.metrics.jsonl`; `python -m integrations.agent_team.cost .local/agent-team` sums them per
agent: session overhead (instructions 368 characters, 18 tool schemas 5,592 characters, once per
session if the client loads all schemas), hook injections (median 186 characters per new message),
tool calls and results. Tokens are reported as an approximation (characters / 4); exact figures
come from the clients' own usage reports.

## Measured on this repository

`python -m integrations.agent_team.bench` provisions a throw-away team and drives separate OS
processes against the API (local PostgreSQL 17, Windows 11, one machine). These are scripted
processes, not language-model agents: the figures describe the channel, not a team's behaviour.

| Measure | Result (15 December 2026) |
|---|---|
| 6 processes reserving an overlapping path at the same instant, 50 rounds | 50 granted, 250 refused, 0 paths with two live holders; losers held nothing |
| Reservation request time (median) | 48 ms |
| 40 direct messages, recipient polling every 1 s | 40 delivered; send request 7.6 ms median; delivery 503 ms median, 987 ms p95, 1033 ms max (bounded by the poll period) |
| 30 hand-offs (claim, release to a named teammate, claim) | 30 taken over with a new epoch; 30 late submits by the former owner refused |

With hooks instead of a poll loop, delivery waits for the recipient's next prompt or tool call;
with no running session, until it starts. Delay between real agents depends on when they run and
is not measured here. The reproducible demo is [demos/agent-sync-team](../demos/agent-sync-team/).

## Live test protocol (three agents)

1. Claude, Codex1 and Codex2 each run with their own `AIS_TEAM_CONFIG`; hooks and `ais-team` on.
2. A manager adds real tasks of this repository with dependencies; each agent claims, reserves its
   paths, submits, and asks another agent for review.
3. Recorded from the server and the metrics files, not from the agents' own reports: message
   delay (sent to first injection or `team_inbox` by the recipient, and to `team_ack`), refused
   reservations and refused edits (conflicts avoided), hand-offs and stale submits refused,
   characters injected per agent, and the clients' token usage for the same period.
4. No agent is restarted for another, and no usage limit is worked around: an agent that stops
   hands off, the others continue.

## Limits

- One API and one database: if they stop, the channel stops (hooks stay silent; use `coord/`).
  The supervisor restarts the API; it restarts PostgreSQL only through the local helper.
- Path reservations are advisory for tools that do not call `team_reserve`; the server cannot
  stop a process from writing a file. They prevent collisions between agents that follow the rule.
- Presence is what an agent states; activity is what the server observed. Neither proves that an
  agent is running now.
- Channel push depends on a research-preview feature of Claude Code and may change.
