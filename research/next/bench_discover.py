"""D1, D2, D3 of s6/PROTOCOLE.md. Reads data/s6-discover-gemma.json, calls no model."""

import json
from statistics import mean

from common import HERE, save

NAMES = {
    "blind": "blind mutations, no model",
    "alone": "model, asked alone",
    "evolve": "model, shown the best",
}


def main():
    raw = json.loads((HERE / "data/s6-discover-gemma.json").read_text("utf-8"))
    best_fit = raw["known"]["-left"]
    runs = {
        arm: sorted((r for r in raw["runs"] if r["arm"] == arm), key=lambda r: r["repeat"])
        for arm in NAMES
    }
    wins = lambda a, b: sum(x["new"] < y["new"] for x, y in zip(runs[a], runs[b], strict=True))
    found = min(
        (r for rows in runs.values() for r in rows), key=lambda r: r["search"]
    )  # chosen without the judges' instances
    beats = {arm: sum(r["new"] < best_fit["new"] for r in rows) for arm, rows in runs.items()}
    save("s6_discover", {
        "data": "synthetic", "source": "Weibull sizes, 1,000 items, boxes of 100; 20 instances to search, 100 new ones to judge; Gemma 4 E4B Q4",
        "best_fit": best_fit, "proposals": 200, "repeats": len(runs["blind"]),
        "arms": {NAMES[a]: {"waste": round(mean(r["new"] for r in rows), 6), "best": min(r["new"] for r in rows), "beats_best_fit": beats[a], "different": round(mean(r["different"] for r in rows), 1), "unusable": round(mean(r["unusable"] for r in rows), 1), "tokens": sum(r["tokens"] for r in rows)} for a, rows in runs.items()},
        "D1": {"wins": wins("evolve", "blind"), "holds": wins("evolve", "blind") == 5},
        "D2": {"wins": wins("evolve", "alone"), "holds": wins("evolve", "alone") == 5},
        "D3": {"found": found["rule"], "arm": NAMES[found["arm"]], "search": found["search"], "new": found["new"], "holds": found["new"] < best_fit["new"]},
        "rules": [{"arm": NAMES[r["arm"]], "repeat": r["repeat"], "new": r["new"], "rule": r["rule"]} for rows in runs.values() for r in rows],
    })  # fmt: skip


if __name__ == "__main__":
    main()
