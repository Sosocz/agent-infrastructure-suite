"""Copy the measured results into the portal, byte for byte, with their hash. The laboratory reads nothing else.

    python research/next/export_lab.py           # write
    python research/next/export_lab.py --check   # fail if the portal is out of date

Also writes engine-cases.test.json: answers of the Python engines that the browser versions must reproduce.
"""

import json
import random
import sys
from hashlib import sha256

from common import HERE, engine, outcomes

TARGET = HERE.parents[1] / "apps" / "dashboard" / "lib" / "lab"


def cases():
    rng = random.Random(20261223)
    horizon, frontier = engine("horizon"), engine("frontier")
    gate, effects, blame = engine("adaptive_gate"), engine("effects"), engine("blame")
    out = {"horizon": [], "frontier": [], "gate": [], "effects": [], "crossing": []}
    for counts, k, alpha in (
        ([3, 7], 4, 0),
        ([5, 5, 10, 80], 4, 0.05),
        ([10, 2, 3, 5, 94], 30, 0.05),
        ([10, 2, 3, 5, 94], 100, 0),
        ([0, 0, 0, 50], 10, 0.05),
        ([12, 9, 7, 12, 10], 10, 0.1),
    ):
        out["horizon"].append([counts, k, alpha, horizon.horizon(counts, k, alpha)])
    for _ in range(6):
        losses = [[int(rng.random() < q) for _ in range(80)] for q in (0.02, 0.06, 0.12, 0.3)]
        r = frontier.frontier(losses, 0.15, 0.05)
        out["frontier"].append([losses, 0.15, 0.05, r["chosen"], [t["p"] for t in r["tested"]]])
    for limit in (None, 10):
        first = [int(rng.random() < 0.5) for _ in range(60)]
        stream = [[int(rng.random() < 0.5 + i / 15) for _ in range(60)] for i in range(8)]
        g = gate.Gate(first, 0.05, limit)
        out["gate"].append([first, stream, limit, [g.submit(c) for c in stream], g.level()])
    for name in effects.STRATEGIES:
        for stale in (False, True):
            r = effects.explore(name, 3, stale)
            out["effects"].append(
                [
                    name,
                    stale,
                    r["states"],
                    r["max_effects"],
                    r["duplicate_history"],
                    r["can_end_unknown"],
                ]
            )
    for hidden, high, low in ((5, 0.9, 0.1), (11, 0.8, 0.3)):
        search, replays = blame.Crossing(16, 0.05), []
        while (t := search.state()["replay_from"]) is not None:
            replays.append([t, rng.random() < (high if t < hidden else low)])
            search.add(*replays[-1])
        out["crossing"].append([16, 0.05, replays, search.state()["step"]])
    return out


def main():
    files = {}
    for path in sorted((HERE / "results").glob("*.json")):
        text = path.read_text(encoding="utf-8")
        files[path.stem] = {"sha256": sha256(text.encode()).hexdigest(), "text": text}
    # Successes per task, to seed the interactive reliability page with real counts
    trials = {}
    for name, run in outcomes().items():
        counts = [0] * (len(run["truth"][0]) + 1)
        for task in run["truth"]:
            counts[task.count("1")] += 1
        trials[name] = counts
    produced = {
        "results.json": {"files": files, "trials": trials},
        "engine-cases.test.json": cases(),
    }
    stale = []
    for name, value in produced.items():
        text = json.dumps(value, indent=1, ensure_ascii=False) + "\n"
        path = TARGET / name
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            stale.append(name)
            if "--check" not in sys.argv:
                path.write_text(text, encoding="utf-8", newline="\n")
    if stale and "--check" in sys.argv:
        sys.exit("out of date: " + ", ".join(stale))
    print("written: " + (", ".join(stale) or "nothing, already up to date"))


if __name__ == "__main__":
    main()
