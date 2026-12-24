"""Freeze the catalogue for the portal: what it shows when the local engine service is not running.

    python research/next/export_lab.py           # write
    python research/next/export_lab.py --check   # fail if the portal is out of date

Also writes engine-cases.test.json: answers of the Python engines that the browser versions must reproduce.
"""

import json
import random
import sys

from catalogue import build
from common import HERE, engine

TARGET = HERE.parents[1] / "apps" / "dashboard" / "lib" / "lab"


def cases():
    rng = random.Random(20261223)
    gate, effects = engine("adaptive_gate"), engine("effects")
    out = {"gate": [], "effects": []}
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
    return out


def main():
    produced = {"snapshot.json": build(), "engine-cases.test.json": cases()}
    if produced["snapshot.json"]["skipped"]:
        sys.exit(f"broken pages: {produced['snapshot.json']['skipped']}")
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
