"""Would `preflight` have stopped the collections that were really lost in S4? Replay of their files, no model called."""

import json
import random
from statistics import mean

from common import HERE, engine, save

SEED, SIZE, DRAWS = 4042026, 40, 400
P = engine("preflight")


def read(name):
    return json.loads((HERE / "data" / f"{name}.json").read_text("utf-8"))


def verdicts(make, needed="stop"):
    got = [P.run(make(random.Random(f"{SEED}{d}")))["verdict"] for d in range(DRAWS)]
    return {v: round(mean(g == v for g in got), 4) for v in ("go", "more", "stop")}


def main():
    # 1. The chain voided on Granite: 24 tokens were not enough. The arms are sequences: the sample is their beginning.
    arms = {x["arm"]: x["rows"] for x in read("annule-s4-chain-granite-banking77-24-jetons")}
    n = len(next(iter(arms.values())))
    rows = lambda some, k: {
        a: [
            {"task": t, "cut": r[3], "unreadable": 0, "tokens": r[1], "right": r[0]}
            for t, r in enumerate(some[a][:k])
        ]
        for a in some
    }
    size = {k: P.run({"arms": rows(arms, k), "planned": n}) for k in (20, 40, 60)}
    spent = sum(r[1] for x in arms.values() for r in x)
    allowed = P.allowed(n, 0.02)
    sure = min(
        t
        for x in arms.values()
        for t in [next((t + 1 for t in range(n) if sum(r[3] for r in x[: t + 1]) > allowed), n)]
    )
    chain = {
        "tokens_spent_for_nothing": spent,
        "sample_verdict": {str(k): v["verdict"] for k, v in size.items()},
        "tokens_of_the_sample": sum(r[1] for x in arms.values() for r in x[:SIZE]),
        "task_where_the_loss_was_certain": sure,
        "tasks_planned": n,
        "tokens_saved_by_the_live_stop": round(
            1 - sum(r[1] for x in arms.values() for r in x[:sure]) / spent, 4
        ),
        "tokens_saved_by_the_sample": round(
            1 - sum(r[1] for x in arms.values() for r in x[:SIZE]) / spent, 4
        ),
    }
    # 2. The search for stale memories on Granite: it could not add up. Sums with right notes only.
    d = read("s4-stale-granite")
    clean = [not r["failed"] for r in d["rates"] if not r["holds_stale"]]
    whole = [{"task": 0, "cut": 0, "unreadable": 0, "tokens": 200, "right": 1}]

    def sums(rng):
        some = rng.sample(clean, SIZE)
        return {
            "arms": {"search": whole},
            "planned": 40,
            "skills": {"sum of right notes": {"right": sum(some), "asked": SIZE, "needed": 0.9}},
        }

    paid = sum(e["tokens"] + e["alone_tokens"] for e in d["episodes"])
    locate = {"sample_verdicts": verdicts(sums), "success_of_the_skill": round(mean(clean), 4), "tokens_spent_for_nothing": paid,
              "tokens_of_the_sample": round(SIZE * paid / sum(e["tasks"] + 24 for e in d["episodes"]))}  # fmt: skip
    # 3. A collection that was sound must not be stopped.
    probes = [p for p in read("s4-self-granite-banking77")["probes"]]

    def sound(rng):
        some = rng.sample(probes, SIZE)
        return {
            "arms": {
                "probes": [
                    {
                        "task": i,
                        "cut": p["cut"],
                        "unreadable": p["none"],
                        "tokens": 200,
                        "right": p["right"],
                    }
                    for i, p in enumerate(some)
                ]
            },
            "planned": 900,
        }

    save(
        "s4_preflight",
        {
            "data": "real",
            "sample": SIZE,
            "draws": DRAWS,
            "lost": {
                "Answers cut by the limit": {
                    k: chain[k] for k in ("tokens_spent_for_nothing", "tokens_of_the_sample")
                },
                "Sums the model got wrong": {
                    k: locate[k] for k in ("tokens_spent_for_nothing", "tokens_of_the_sample")
                },
            },
            "chain_cut_answers": chain,
            "search_without_the_skill": locate,
            "sound_collection": {"sample_verdicts": verdicts(sound)},
        },
    )


if __name__ == "__main__":
    main()
