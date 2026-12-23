# AIS Agent Supervisor

Agent Supervisor uses Agent Sync to look for eligible tasks and direct review requests. It polls using existing local credentials. A model call starts only for an eligible event, an available agent and an operator-approved task. Configure skills per task and agent. Agent Sync applies prerequisites and atomically claims task revisions and lease epochs. An interrupted or unsubmitted task becomes eligible for another qualified agent after release or expiration. Review requests wake at most once per agent and task. Notes and broadcasts never launch a process. An idle supervisor polls without calling providers.

## Local configuration

Install the client source bundle into a private directory and add its sdk/python directory to PYTHONPATH. Set up Agent Sync through its existing Windows supervisor. Put the Agent Supervisor JSON configuration in a private local folder. Use absolute paths and a state folder separate from the existing Sync identity files. Example for one of the four agent entries:

```json
{
  "workspace": "E:/projects/agent-infrastructure-suite",
  "sync_workspace": "<existing public Sync workspace ID>",
  "state": "E:/projects/agent-infrastructure-suite/.local/agent-supervisor",
  "poll_seconds": 15,
  "agents": {
    "codex2": {
      "provider": "codex",
      "executable": "<absolute path to existing native codex.exe>",
      "profile": "<absolute path to existing Codex2 CODEX_HOME>",
      "sync_config": "<absolute path to existing codex2.json>",
      "subscription_only_confirmed": false,
      "enabled": false,
      "session": null,
      "skills": ["math", "review"],
      "seconds": 300,
      "runs_per_day": 3,
      "tokens_per_day": 20000,
      "max_turns": 2
    }
  },
  "tasks": {
    "T70": { "skills": ["math"], "transfer_id": null }
  }
}
```

Add Claude with provider claude and the existing Claude Code configuration directory. Add the remaining Codex identities with their distinct existing Codex homes. Use UUIDs for explicit session resumption. Codex2 and Codex3 always receive model gpt-6.2-sol and reasoning effort medium for both new and resumed sessions. No account is created or switched. Provider keys inherited from the shell are excluded from the worker environment. Review existing profile settings, hooks and MCP servers before enabling unattended work.

Set subscription_only_confirmed and enabled only for profiles already verified to use existing subscription allowance without paid overage. The flag records an operator check. A local configuration cannot prove account billing behavior. Daily runs and elapsed runtime are enforced locally. Token limits use reported usage and can overshoot by an in-flight turn. Missing usage consumes the remaining daily allocation locally. Claude receives max_turns. Codex is bounded by the elapsed runtime and reported usage.

## Commands

Use `python -m integrations.agent_supervisor COMMAND --config PATH`. Add `--agent NAME` for one identity.

- start launches the watchdog and starts eligible agents. Global start uses the enabled flags.
- pause drains active work and blocks new wakes.
- resume allows new wakes after pause.
- stop requests interruption, records session metadata and terminates active worker processes. Global stop also exits the watchdog.
- status reports control modes, current tasks, usage counters and known reset times.

The watchdog restarts the scheduler after a crash. To use the existing Windows scheduled supervisor at logon, add the optional agent_supervisor_config path to its private .local/agent-sync/service.json. That hook only launches the watchdog. It does not activate disabled agents or change saved control modes.

A known provider limit suspends that agent. An optional quota_status_file accepts trusted local evidence with available true and checked_at as a Unix timestamp after the observed limit and any known reset time. The scheduler retries same-agent work only when that evidence arrives. An elapsed clock alone never authorizes a retry. The two providers currently have no verified automatic producer for this file in this integration.

Agent sessions are checkpointed from structured CLI events. Workers are instructed to persist incremental project progress. A task may carry an operator-selected existing Agent Transfer receipt. The worker must revalidate it before reuse. This adapter does not publish an artifact or invent completion evidence. An ambiguous shutdown holds the work rather than duplicating it. After checking that the worker exited and reconciling its Sync lease and project checkpoint, stop the supervisor and use resume with --agent and --recover to clear its ambiguous status. The attempt remains recorded.

The simulated validation uses four subprocesses without AI calls. A second validation runs them against a disposable Agent Sync workspace on the dedicated test database.
