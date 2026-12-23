"""Reduce the public tau2-bench trajectories to outcome bits. The clone is read as data, never executed.

    python -I research/next/data/extract_tau2.py CLONE/data/tau2/results/final OUT.json

truth: official reward of the trial (1 = task solved). proxy: every reference action was matched, a cheap
check that the benchmark computes but does not use for this reward basis ("-" when it has no reference action).
"""

import hashlib
import json
import sys
from pathlib import Path


def bits(values):
    return "".join("-" if v is None else str(int(v)) for v in values)


def main(source, out):
    runs = {}
    for path in sorted(Path(source).glob("*.json")):
        raw = path.read_bytes()
        tasks = {}
        for sim in json.loads(raw)["simulations"]:
            info = sim["reward_info"]
            checks = info.get("action_checks")
            proxy = None if checks is None else all(c["action_match"] for c in checks)
            tasks.setdefault(str(sim["task_id"]), []).append(
                (sim["trial"], info["reward"] == 1.0, proxy)
            )
        tasks = {t: sorted(v) for t, v in sorted(tasks.items())}
        name = path.stem.replace("_gpt-4.1-2025-04-14_4trials", "")
        runs[name] = {
            "source_sha256": hashlib.sha256(raw).hexdigest(),
            "truth": [bits(x[1] for x in v) for v in tasks.values()],
            "proxy": [bits(x[2] for x in v) for v in tasks.values()],
        }
    doc = {
        "source": "https://github.com/sierra-research/tau2-bench data/tau2/results/final",
        "commit": "9daa383",
        "licence": "MIT, Copyright (c) 2025 Sierra Research. Derived outcome bits only, no transcript.",
        "layout": "one string per task, one character per trial, tasks in the same order inside a domain",
        "runs": runs,
    }
    Path(out).write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(*sys.argv[1:])
