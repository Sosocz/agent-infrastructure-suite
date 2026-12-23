"""L3 of s4/PROTOCOLE.md (exploratory): which skill fails when a model searches its notes, and what if code adds up?

Reads data/s4-split-*.json (rates and searches) and data/s4-steps-*.json (additions written, or total announced).
"""

import json
from statistics import mean

from common import HERE, engine, save

P = engine("preflight")


def main():
    models = {}
    for path in sorted((HERE / "data").glob("s4-split-*.json")):
        model, d = path.stem[9:], json.loads(path.read_text("utf-8"))
        steps = json.loads((HERE / f"data/s4-steps-{model}.json").read_text("utf-8"))
        e, cell = (
            d["episodes"],
            {
                "by_size": {
                    f"{s} prices": {k: d["rates"][k][s] for k in ("read", "added", "both")}
                    for s in d["rates"]["read"]
                }
            },
        )
        for way in ("steps written", "total announced"):
            right, asked = (sum(steps[s][way][k] for s in ("8", "12")) for k in (0, 1))
            cell[way] = {
                "right": right,
                "asked": asked,
                "success": round(right / asked, 4) if asked else None,
            }
        if e:
            right = sum(x["done"] and x["right"] for x in e)
            cell["search"] = {
                "episodes": len(e), "right_sets": round(right / len(e), 4), "right_sets_at_least": round(P.bounds(right, len(e))[0], 4),
                "questions": round(mean(x["tasks"] for x in e), 2), "one_by_one": 24, "fewer_questions": round(1 - mean(x["tasks"] for x in e) / 24, 4),
                "one_by_one_right_sets": round(mean(x["alone_right"] for x in e), 4), "tokens_saved": round(1 - mean(x["tokens"] for x in e) / mean(x["alone_tokens"] for x in e), 4),
                "criterion_met": right / len(e) >= 0.95 and mean(x["tasks"] for x in e) <= 18}  # fmt: skip
        models[model] = cell
    save(
        "s4_split",
        {"data": "model", "source": "invented price lists read by local models", "models": models},
    )


if __name__ == "__main__":
    main()
