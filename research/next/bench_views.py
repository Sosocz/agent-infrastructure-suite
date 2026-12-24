"""V1, V2, V3 of s5/PROTOCOLE.md: which eight memories to show, on contract clauses (LEDGAR). No language model is called.

uv run --no-project --python 3.12 --with-requirements s5/requirements.txt python bench_views.py
"""

import random
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent / "s5"))
from common import save
from explore import ARMS, aged, play, world

SERIES, STEPS, SIZES, DRAWS = 40, 600, (12, 40), 4000
CHOICES = {
    "nearest words": ARMS["words"],
    "nearest meaning": ARMS["sense"],
    "meaning and age": ("sense", aged(300)),
    "chosen": ARMS["2 strikes of 3, age 300"],
}


def main():
    half, seen = STEPS // 2, {}  # (choice, size) -> series x (before, after, all) x measures
    for size in SIZES:
        for s in range(SERIES):
            w = world("ledgar", size, s, STEPS)
            for a, (sim, pick) in CHOICES.items():
                r = play(w, w[sim], pick)
                seen.setdefault((a, size), []).append(
                    [r[:half].mean(0), r[half:].mean(0), r.mean(0)]
                )
    seen = {k: np.array(v) for k, v in seen.items()}
    rng = random.Random(5052026)
    draws = np.array([rng.choices(range(SERIES), k=SERIES) for _ in range(DRAWS)])

    def gap(a, b, when):
        d = np.mean([seen[a, z][:, when, 0] - seen[b, z][:, when, 0] for z in SIZES], 0)
        m = np.sort(d[draws].mean(1))
        return {"gain": round(float(d.mean()), 4), "from": round(float(m[int(0.025 * DRAWS)]), 4), "to": round(float(m[int(0.975 * DRAWS) - 1]), 4),
                "p": round((1 + int((m <= 0).sum())) / (DRAWS + 1), 5)}  # fmt: skip

    v1, v2, before, v3 = gap("nearest meaning", "nearest words", 2), gap("chosen", "nearest meaning", 1), gap("chosen", "nearest meaning", 0), gap("chosen", "meaning and age", 1)  # fmt: skip
    ok = lambda g, need: g["gain"] >= need and g["from"] > 0
    save("s5_views", {
        "data": "real", "source": "LEDGAR in LexGLUE, CC-BY-4.0", "series": SERIES, "tasks": STEPS,
        "V1": v1 | {"holds": ok(v1, 0.05)},
        "V2": v2 | {"before_the_change": before, "holds": ok(v2, 0.1) and before["gain"] >= -0.01},
        "V3": v3 | {"holds": ok(v3, 0.02)},
        "views": {f"{z} meanings": {a: {"before": round(float(seen[a, z][:, 0, 0].mean()), 4), "after": round(float(seen[a, z][:, 1, 0].mean()), 4),
                                        "outdated_shown_after": round(float(seen[a, z][:, 1, 2].mean()), 4)} for a in CHOICES} for z in SIZES},
    })  # fmt: skip


if __name__ == "__main__":
    main()
