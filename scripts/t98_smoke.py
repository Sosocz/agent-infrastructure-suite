"""T98 ZIP qualification: every T88 journey, then the correctable-knowledge guide as shipped."""

import os
import re
import tomllib

from scripts import t75_pilot as pilot
from scripts import t79_smoke as base
from scripts import t88_smoke as previous

versions = ("T78", "T98")
prepare_upgrade = previous.prepare_upgrade

PROGRAM = """
import json, sys
scope = json.loads(sys.stdin.read())
exec(compile(scope.pop("code"), "correctable-knowledge.md", "exec"), scope)
print(json.dumps({
    "before": scope["before"]["status"],
    "after": scope["after"]["status"],
    "federation": scope["answer"]["status"],
    "secure_sum": scope["total"]["statistics"]["patients"],
}))
"""


def validate(install, server, owner, label, old_state=None):
    report = previous.validate(install, server, owner, label, old_state=old_state)
    guide = (install.client / "docs/correctable-knowledge.md").read_text(encoding="utf-8")
    lock = tomllib.loads((install.client / "uv.lock").read_text(encoding="utf-8"))
    pinned = next(p["version"] for p in lock["package"] if p["name"] == "cryptography")
    # Signatures need the optional `verify` dependencies of the client, taken from its own lock.
    pilot.run(
        [
            "uv",
            "pip",
            "install",
            "--offline",
            "--python",
            install.cpython,
            "cryptography==" + pinned,
        ],
        install.log,
        env=dict(os.environ),
    )
    grants = ["audit", "knowledge", "datasets"]
    keys = install.issue(
        owner,
        label + "-guide",
        {
            k: (r, grants)
            for k, r in (("m", "manager"), ("p", "manager"), ("o", "observer"), ("a", "agent"))
        },
    )
    done = base.python(
        install,
        PROGRAM,
        {
            "code": "\n".join(re.findall(r"```python\n(.*?)```", guide, re.DOTALL)),
            "API_URL": server.base,
            "MANAGER_KEY": keys["m"][1],
            "APPROVER_KEY": keys["p"][1],
            "OBSERVER_ID": keys["o"][0],
            "OBSERVER_KEY": keys["o"][1],
            "AGENT_ID": keys["a"][0],
        },
    )
    ok = (done["before"], done["after"], done["federation"]) == (
        "supported",
        "contradicted",
        "agreed",
    )
    pilot.check(
        f"{label}: shipped guide runs, conclusions, autonomy, federation and secure sum",
        ok and abs(done["secure_sum"] - 400) < 200,
        done,
    )
    return report | {"T98": done}


if __name__ == "__main__":
    import sys

    raise SystemExit(pilot.main(extension=sys.modules[__name__]))
