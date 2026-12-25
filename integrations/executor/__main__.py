"""Run one claimed Sync task's action in the sandbox, under its Autonomy permit.

    AIS_URL=https://api.example AIS_AGENT_KEY=ais_... AIS_REDEEMER_KEY=ais_... \\
      python -m integrations.executor action.json ./inputs

action.json: {"autonomy", "permit", "workspace", "task", "revision", "epoch", "image", "argv", "input_sha256"}.
Optional "flow": {"tree", "flow"}: the process is suspended, resumed and stopped with that AIS flow.
Prints the report as JSON (stdout is the action's output digest, never its bytes). Exit 0 only when the action
ran, succeeded and its result was accepted with the claim's epoch.
"""

import json
import os
import sys
from pathlib import Path

import httpx
from ais_client import APIError, Client

from integrations.executor import Action, Executor, FlowControl, Refused, Sandbox


def main(argv):
    if len(argv) != 2:
        sys.exit(__doc__)
    spec = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    autonomy, permit = spec.pop("autonomy"), spec.pop("permit")
    flow = spec.pop("flow", None)
    action = Action(**spec | {"argv": tuple(spec["argv"])})
    url = os.environ["AIS_URL"]
    with (
        Client(url, os.environ.pop("AIS_AGENT_KEY")) as agent,
        Client(url, os.environ.pop("AIS_REDEEMER_KEY")) as redeemer,
    ):
        try:
            control = FlowControl(agent, flow["tree"], flow["flow"]) if flow else None
            report = Executor(agent, redeemer, Sandbox()).run(
                autonomy, permit, action, Path(argv[1]), control
            )
        except (Refused, APIError) as refused:
            print(json.dumps({"ran": False, "refused": refused.code}))
            return 1
        except httpx.HTTPError:  # reading the flow, before anything ran
            print(json.dumps({"ran": False, "refused": "unreachable"}))
            return 1
    print(
        json.dumps(
            {
                "ran": True,
                "action_sha256": report.action_sha256,
                "exit_code": report.outcome.exit_code,
                "timed_out": report.outcome.timed_out,
                "stopped": report.outcome.stopped,
                "suspended_seconds": round(report.outcome.suspended_seconds, 1),
                "container_left": report.outcome.container_left,
                "result_sha256": report.outcome.sha256,
                "submitted": report.submitted is not None,
                "refused": report.refused,
            }
        )
    )
    return 0 if report.submitted is not None else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
