"""EXHAUSTIVE over a bounded model: every strategy, every interleaving, one to five attempts."""

from common import engine, save

E = engine("effects")

save(
    "effects",
    {
        "data": "bounded model checking, not a measurement",
        "strategies": {s: E.explore(s) for s in E.STRATEGIES},
        "stale_reads": {s: E.explore(s, stale=True) for s in ("lookup", "expiring", "versioned")},
        "max_effects_by_attempts": {
            s: [E.explore(s, n)["max_effects"] for n in range(1, 6)] for s in E.STRATEGIES
        },
    },
)
