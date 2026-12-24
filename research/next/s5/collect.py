"""V4 and V5 of s5/PROTOCOLE.md: a language model files contract clauses with the eight memories each arm chose.

    python s5/collect.py <name of the model> show        through s4/run.sh, with AIS_COLLECT=s5/collect.py

Every arm has the same checked memories: only the choice and the order of the eight shown differ, so answers are paired.
"""

import json
import os
import random
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "s2"), str(Path(__file__).parent)]
from explore import ARMS, SEED, play, world
from harness import Harness, Invalid

SERIES, STEPS, MEANINGS, SAMPLE = 4, 300, 12, 40
NOTICE = "The list goes from the oldest to the most recent. Codes can change over time: when two lines disagree, the most recent one is right.\n"
WAYS = {  # which memories, and whether they are given in order of date with the notice
    "words": ("words", False), "meaning": ("sense", False), "meaning, dated": ("sense", True),
    "chosen": ("2 strikes of 3, age 300", False), "chosen, dated": ("2 strikes of 3, age 300", True),
}  # fmt: skip
H = None


def question(lines, text, dated=False):
    listed = "\n".join(f"- {t} => {c}" for t, c in lines) or "(none yet)"
    return f"Contract clauses already filed, each with its code:\n{NOTICE if dated else ''}{listed}\n\nNew clause: {text}\nWhich code fits the new clause? Reply with one code only, or with the word none if no code fits."


def read(text, codes):
    found = [c for c in re.findall(r"[A-Z]\d\d", text) if c in codes]
    return codes.index(found[-1]) if found else None


def series(s, name="ledgar"):
    """The tasks of one series, with the memories each arm shows."""
    w = world(name, MEANINGS, s, STEPS)
    rng = random.Random(f"{SEED}codes{name}{s}")
    codes = [f"{a}{b}" for a, b in zip(rng.sample("ABCDEFGHJKLMNPQRSTUVWXYZ", MEANINGS), rng.sample(range(10, 99), MEANINGS))]  # fmt: skip
    views = {}
    for arm in {a for a, _ in WAYS.values()}:
        sim, pick = ARMS[arm]
        seen = views[arm] = [[] for _ in range(STEPS)]

        def keep(sim, have, code, t, state, pick=pick, seen=seen):
            seen[t] = [(int(j), int(code[j])) for j in pick(sim, have, code, t, state)]
            return [j for j, _ in seen[t]]

        play(w, w[sim], keep)
    right = [int(w["after"][c] if t >= STEPS // 2 else c) for t, c in enumerate(w["truth"])]
    return {"s": s, "texts": w["texts"], "codes": codes, "views": views, "right": right, "truth": w["truth"], "sense": w["sense"]}  # fmt: skip


def show(model):
    worlds = [series(s) for s in range(SERIES)]

    def one(job):
        s, t, way = job
        w, (arm, dated) = worlds[s], WAYS[way]
        view = sorted(w["views"][arm][t]) if dated else w["views"][arm][t][::-1]
        g = H.ask(
            question([(w["texts"][j], w["codes"][c]) for j, c in view], w["texts"][t], dated), 200
        )
        said = read(g["text"], w["codes"])
        lost = (
            1 if g["cut"] else 2 if view and said is None and "none" not in g["text"].lower() else 0
        )
        H.note(way, lost)
        return {"way": way, "series": s, "task": t, "right": int(said == w["right"][t]), "none": int(said is None), "lost": lost, "tokens": g["in"] + g["out"]}  # fmt: skip

    def skill(t):
        w = worlds[0]
        same = [
            int(j) for j in (-w["sense"][t]).argsort() if j != t and w["truth"][j] == w["truth"][t]
        ][:8]
        g = H.ask(
            question([(w["texts"][j], w["codes"][w["truth"][j]]) for j in same], w["texts"][t]), 200
        )
        return read(g["text"], w["codes"]) == w["truth"][t]

    start = time.time()
    known = H.each(skill, range(SAMPLE))
    part = H.each(one, [(0, t, way) for way in WAYS for t in range(3, STEPS, STEPS // SAMPLE)][::1])
    rows = lambda way: [{"task": r["task"], "cut": r["lost"] == 1, "unreadable": r["lost"] == 2, "tokens": r["tokens"], "right": r["right"]} for r in part if r["way"] == way]  # fmt: skip
    H.qualify({
        "arms": {way: rows(way) for way in WAYS}, "planned": SERIES * STEPS, "effect": 0.05,
        "skills": {"use right memories": {"right": sum(known), "asked": SAMPLE, "needed": 0.7}},
        "repeat": H.noise([f"Reply with the word {c} only." for c in worlds[0]["codes"]], limit=20),
        "settings": {way: {"limit": 200, "temperature": 0.0} for way in WAYS},
    })  # fmt: skip
    got = H.each(one, [(s, t, way) for s in range(SERIES) for t in range(STEPS) for way in WAYS])
    (ROOT / f"data/s5-show-{model}.json").write_text(
        json.dumps(got) + "\n", encoding="utf-8", newline="\n"
    )
    print(model, "show", len(got), "answers", round(time.time() - start), "s", flush=True)


if __name__ == "__main__":
    H = Harness(
        sys.argv[1], "s5-" + "-".join(sys.argv[2:]), slots=int(os.environ.get("AIS_PARALLEL", "16"))
    )
    try:
        globals()[sys.argv[2]](sys.argv[1], *sys.argv[3:])
    except Invalid as why:
        print("STOPPED", *sys.argv[1:], why, flush=True)
    print(H.asked, "answers used,", H.reused, "already known,", H.tokens, "tokens", flush=True)
    H.close()
