# Executor: run an agent action under a claim, a permit and a sandbox

`integrations/executor` runs one action of an agent at the point of effect. Three controls must all agree,
and none of them trusts the agent:

| Control | Who decides | What the executor checks, before anything runs |
|---|---|---|
| Sync claim | Sync, by fencing epoch | The action names the claim's epoch. The executor extends the lease with it first; a task claimed since by another agent answers `stale_version` and nothing runs. The permit is not consumed. While the action runs, the executor keeps extending the lease and stops the container if the claim is lost. |
| Autonomy permit | A manager, approved by a second manager while the ladder is supervised | The executor redeems the permit for the SHA-256 of the exact action bytes, once (`Autonomy.execute`). Other bytes: `action_mismatch`. A used, expired or demoted permit: `permit_unavailable`, `autonomy_reduced`. It then runs the bytes it redeemed. |
| Docker sandbox | The operator's Docker | No network, read-only root file system, every capability dropped, no privilege escalation, user 65534, process, memory and CPU limits, limited running time, inputs mounted read-only, image pinned by digest. No Docker: `sandbox_unavailable`, never a run on the host. |

The inputs folder must have the digest the Sync task was created with (`tree_digest`), or `input_mismatch`.
The digest of the action's standard output is submitted with the same epoch. If the claim was lost during the
run, the result is refused and the report says so: the effect happened, its result does not count.

The executor holds the agent's Sync key and the manager key that redeems permits. It never holds the observer
key: the outcome is recorded by the Autonomy observer, with the result digest as evidence.

## While it runs

- **Lease.** The lease is short (`lease_seconds`, 60 by default) and renewed every third of it. If AIS refuses the
  renewal, another agent holds the task: the container is killed. If AIS cannot be reached, the process continues
  only until the last confirmed lease ends (`lease_unconfirmed`), even while a request is still waiting for an answer.
- **Suspend, resume, stop.** With `FlowControl`, the process follows an AIS flow. A preempted or suspended flow
  freezes the container (`docker pause`: memory kept, no processor time). Its resumption by the same holder lets it
  continue at the instruction where it was. A committed or cancelled flow, or one resumed by an heir, ends it.
  Suspended time does not count in `timeout` and is limited by `max_suspended` (one hour by default).
  Only the state that Docker reports counts: a container resumed by hand is suspended again.
- **Output.** Beyond `output_limit` (4 MiB), the action is stopped (`output_too_large`).
- **Result.** After a network failure, the same submission is repeated while the lease lasts, then reported as
  `result_unconfirmed`. The action never runs twice.
- **Labels.** `Sandbox(labels={"ais.resource": …})` marks the container for the [Docker inventory](inventory.md).

## Use

```python
from ais_client import Client
from integrations.executor import Action, Executor, Sandbox, tree_digest

action = Action(workspace, "build", revision=1, epoch=claim["epoch"],
                image="python@sha256:…", argv=("python", "build.py"), input_sha256=tree_digest("inputs"))
# A manager requests the permit for action.digest(); a second manager approves it while supervised.
report = Executor(agent_client, redeemer_client, Sandbox(timeout=60)).run(ladder, permit, action, "inputs")
```

To follow a flow, add `control=FlowControl(agent_client, tree, flow)`, or `"flow": {"tree": …, "flow": …}` in the
JSON file of the command line.

Command line, with the keys in the environment (read once, then removed from it):

```powershell
$env:AIS_URL="https://api.example"; $env:AIS_AGENT_KEY="ais_…"; $env:AIS_REDEEMER_KEY="ais_…"; python -m integrations.executor action.json inputs
```

## Evidence

- `tests/api/test_executor.py`, against the API and PostgreSQL: a run submits its result with the epoch; a
  permit runs one action once, even when it fails; other bytes are refused before running; a stale claim runs
  nothing and leaves the permit authorized; changed inputs and a missing sandbox refuse. The lease is renewed
  during the run; a takeover, an unreachable server and a cancelled flow each end the container; a preempted flow
  suspends it once and its resumption continues it.
- `tests/test_executor_docker.py`, in real containers: inputs readable; network, root file system, inputs
  folder and `setuid(0)` refused; user 65534 with no effective capability; a timeout kills and removes the
  container; a suspended process stands still, then finishes its own count from where it was; a suspended process
  can be ended. It is skipped where Docker is absent, as inside the test-suite container: run it on a host.

## Limits

- Docker shares the host kernel. Against kernel escapes use a stronger runtime (`Sandbox(runtime="runsc")`
  for gVisor, or a microVM runtime): the executor passes it through but was not tested with one here.
- The sandbox has no network by design, so the executor cannot perform effects on external systems. Those
  stay with Verify's cooperating providers.
- A suspended process stays on its machine and keeps its memory. Moving it to another machine is not provided.
- `container_left` in the outcome names a container that Docker did not confirm as removed.
- The state of a flow is read once per second: a process runs for up to about two seconds after a suspension.
- If the executor itself is killed, its container stays, running or suspended, until the operator removes it. Its
  result can no longer be submitted. Labels let the Docker inventory list it.
