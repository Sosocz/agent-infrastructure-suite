"""Sections 4 and 8 of s2/PROTOCOLE.md, on answers of a real local model collected by s2/collect_model.py.

python bench_model.py votes|memory
"""

import json
import random
import sys
from math import comb
from statistics import mean

from common import HERE, engine, save

SEED, MODEL = 910023, "Qwen4-35B-A3B, UD-Q4_K_M, llama.cpp b13559, local, reasoning off"


# ---------------------------------------------------------------- stopping a vote
def fixed(n):
    return lambda e, votes: (e.standing(votes[:n])[0], n)


def adaptive_consistency(e, votes):
    """Aggarwal et al. 2023: stop when the leader beats the runner-up with posterior probability 0.95."""
    for n in range(1, len(votes) + 1):
        _, a, b = e.standing(votes[:n])
        if sum(comb(a + b + 1, k) for k in range(a + 1)) / 2 ** (a + b + 1) >= 0.95:
            break
    return e.standing(votes[:n])[0], n


def votes():
    e = engine("compute_controller")
    rows = [
        json.loads(x)
        for x in (HERE / "data" / "votes-local.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    home = [r for r in rows if r["family"] != "story"]
    away = [r for r in rows if r["family"] == "story"]
    rules = {
        "one_answer": fixed(1),
        "fixed_3": fixed(3),
        "fixed_5": fixed(5),
        "full_vote_of_9": fixed(9),
        "certain_stop": lambda e, v: e.play(v),
        "adaptive_consistency": adaptive_consistency,
    }

    def score(rule, group):
        got = [(rule(e, r["answers"]), r) for r in group]
        return {
            "samples": round(mean(n for (_, n), _ in got), 3),
            "decision_changed": round(
                mean(d != e.standing(r["answers"])[0] for (d, _), r in got), 4
            ),
            "right": round(mean(d == r["truth"] for (d, _), r in got), 4),
        }

    out = {
        k: {"known_families": score(f, home), "reserved_family": score(f, away)}
        for k, f in rules.items()
    }
    certified = {}
    for limit in (0.05, 0.1):
        rng, runs = random.Random(SEED), []
        for _ in range(300):
            mix = rng.sample(home, len(home))
            learn, test = mix[: len(mix) // 2], mix[len(mix) // 2 :]
            margin, _ = e.certify([r["answers"] for r in learn], limit, 0.05)
            rule = lambda e, v, margin=margin: e.play(v, margin)
            runs.append((margin, score(rule, test), score(rule, away)))
        certified[str(limit)] = {
            "answers": round(mean(m is not None for m, _, _ in runs), 4),
            "mean_margin": round(mean(m for m, _, _ in runs if m), 3)
            if any(m for m, _, _ in runs)
            else None,
            **{
                name: {
                    k: round(mean(r[i][k] for r in runs), 4)
                    for k in ("samples", "decision_changed", "right")
                }
                | {"promise_broken": round(mean(r[i]["decision_changed"] > limit for r in runs), 4)}
                for i, name in ((1, "known_families"), (2, "reserved_family"))
            },
        }
    save(
        "s2_votes",
        {
            "data": "real",
            "model": MODEL,
            "questions": {"known_families": len(home), "reserved_family": len(away)},
            "samples_per_question": 9,
            "right_by_family_full_vote": {
                f: round(
                    mean(
                        e.standing(r["answers"])[0] == r["truth"] for r in rows if r["family"] == f
                    ),
                    4,
                )
                for f in sorted({r["family"] for r in rows})
            },
            "rules": out,
            "certified_margin": certified,
            "completion_tokens": sum(r["completion_tokens"] for r in rows),
        },
    )


# ---------------------------------------------------------------- memories
def memory():
    raw = json.loads((HERE / "data" / "memory-local.json").read_text(encoding="utf-8"))
    streams = [s["rows"] for s in raw["streams"]]
    names = {
        "none": "no_memory",
        "raw": "last_10_episodes",
        "bank": "reasoning_bank",
        "controlled": "bank_under_lifecycle",
    }
    spans = {"before_the_change": (0, 50), "after_the_change": (50, 100), "last_25": (75, 100)}
    arms = {}
    for key, name in names.items():
        arms[name] = {
            s: round(mean(r["right"][key] for x in streams for r in x[a:b]), 4)
            for s, (a, b) in spans.items()
        } | {"tokens_per_task": round(mean(r["tokens"][key] for x in streams for r in x), 1)}
    save(
        "s2_memory",
        {
            "data": "real",
            "model": MODEL,
            "setting": "invented routing tasks with a hidden rule, reversed after 50 of 100 tasks; answers come from the model",
            "prompt": {
                "name": "ReasoningBank PARALLEL_SI, official text",
                "sha256": raw["prompt_sha256"],
            },
            "streams": len(streams),
            "tasks": sum(map(len, streams)),
            "arms": arms,
            "per_stream_after_the_change": [
                {n: round(mean(r["right"][k] for r in x[50:]), 3) for k, n in names.items()}
                for x in streams
            ],
            "events": [
                [{"task": r["task"], "event": r["event"]} for r in x if r["event"]] for x in streams
            ],
            "lessons_kept": [len(s["bank"]) for s in raw["streams"]],
            "deviations": [
                "retrieval by shared words, not by an embedding model",
                "one induction every five tasks, on five trajectories",
                "success is given by the environment, not by a language-model judge",
                "one-word answers, no web page",
            ],
        },
    )


if __name__ == "__main__":
    globals()[sys.argv[1]]()
