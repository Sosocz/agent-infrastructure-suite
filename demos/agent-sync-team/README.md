# Demo: Agent Sync as the channel of a coding-agent team

A reproducible demonstration on one Windows machine. It shows what a team of coding agents
(Claude Code, Codex, any MCP client) gets from Agent Sync, measured on real PostgreSQL with
separate OS processes. Nothing is installed system-wide and nothing leaves the machine.

```powershell
.venv\Scripts\python demos\agent-sync-team\demo.py
```

It starts the supervised service if needed, creates a throw-away team of six agents, measures,
restarts and crashes the service, and writes `report.json` and `report.md` under
`.local/agent-sync-demo/<UTC time>/`. One run takes about two minutes.

## Result of 15 December 2026 (Windows 11, Python 3.13, PostgreSQL 17, one machine)

| Measure | Result |
|---|---|
| Simultaneous reservations of one path (6 processes x 50 rounds) | 50 granted, 250 refused, 0 paths with two holders |
| Reservation request, median | 48 ms |
| Direct messages delivered (recipient polls every 1 s) | 40/40; median 541 ms, p95 1014 ms |
| Task hand-offs | 30/30 taken over with a new epoch; 30 late submits refused |
| Hook run (a new process per call), median / p95 | prompt 390 / 402 ms; edit guard 387 / 407 ms |
| Context added per new message (median) | 186 characters |
| Restart (stop, start, healthy) | 3.05 s |
| API process killed, healthy again | 3.06 s |
| Messages, leases and live reservations kept across restart and crash; expired reservation taken over with a new epoch | yes |

These are scripted processes, not language-model agents: they bound what the channel costs and
guarantees. A team's real delays depend on when its agents run; see the live test protocol in
[docs/agent-team.md](../../docs/agent-team.md).

## What to show

1. Two agents ask for the same file at the same instant: one gets it, the other is refused and
   takes nothing (all-or-nothing reservation).
2. An agent hits its usage limit: `team_handoff` returns its task and files; a teammate claims the
   task with a new epoch; the late result of the first agent is refused.
3. The machine restarts or the API crashes: unread messages, leases and reservations are still
   there; the supervisor brings the API back in about 3 seconds.
4. A Claude Code or Codex session is about to edit a file a teammate reserved: the PreToolUse hook
   refuses the edit and says who holds it until when.
