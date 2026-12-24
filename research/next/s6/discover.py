"""D1, D2, D3 of s6/PROTOCOLE.md: does a language model discover a better packing rule than blind mutation?

    AIS_COLLECT=s6/discover.py s4/run.sh <server> <model> gemma "-ngl 99 -np 16 -c 32768" discover

A rule is ONE arithmetic expression. It is parsed, checked against a closed list of nodes, then computed by this file.
Nothing written by the model is ever executed.
"""

import ast
import json
import os
import random
import re
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "s2")]
from harness import Harness

SEED, FULL, ITEMS, ROUNDS, WIDTH, REPEATS, BIGGEST = 6062026, 100, 1000, 10, 20, 5, 60
NAMES = {"item": np.arange(FULL + 1)[:, None].astype(float), "room": np.arange(FULL + 1)[None, :].astype(float), "full": float(FULL)}  # fmt: skip
NAMES["left"] = NAMES["room"] - NAMES["item"]
TWO = {ast.Add: np.add, ast.Sub: np.subtract, ast.Mult: np.multiply, ast.Div: np.divide, ast.Pow: np.power, ast.Mod: np.mod}  # fmt: skip
CALL = {
    "min": np.minimum,
    "max": np.maximum,
    "abs": np.abs,
    "sqrt": np.sqrt,
    "log": np.log,
    "exp": np.exp,
}
TEST = {ast.Lt: np.less, ast.LtE: np.less_equal, ast.Gt: np.greater, ast.GtE: np.greater_equal, ast.Eq: np.equal, ast.NotEq: np.not_equal}  # fmt: skip


def value(n):
    if isinstance(n, ast.Constant) and type(n.value) in (int, float) and abs(n.value) < 1e6:
        return float(n.value)
    if isinstance(n, ast.Name) and n.id in NAMES:
        return NAMES[n.id]
    if isinstance(n, ast.BinOp) and type(n.op) in TWO:
        return TWO[type(n.op)](value(n.left), value(n.right))
    if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
        return -value(n.operand) if isinstance(n.op, ast.USub) else value(n.operand)
    if isinstance(n, ast.Compare) and len(n.ops) == 1 and type(n.ops[0]) in TEST:
        return np.asarray(TEST[type(n.ops[0])](value(n.left), value(n.comparators[0])), float)
    if isinstance(n, ast.BoolOp):
        parts = [np.asarray(value(x)) != 0 for x in n.values]
        return np.asarray((np.logical_and if isinstance(n.op, ast.And) else np.logical_or).reduce(np.broadcast_arrays(*parts)), float)  # fmt: skip
    if isinstance(n, ast.IfExp):
        return np.where(np.asarray(value(n.test)) != 0, value(n.body), value(n.orelse))
    if (
        isinstance(n, ast.Call)
        and isinstance(n.func, ast.Name)
        and n.func.id in CALL
        and not n.keywords
    ):
        args = [value(a) for a in n.args]
        if n.func.id in ("min", "max") and len(args) >= 2:
            out = args[0]
            for a in args[1:]:
                out = CALL[n.func.id](out, a)
            return out
        if n.func.id not in ("min", "max") and len(args) == 1:
            return CALL[n.func.id](args[0])
    raise ValueError("outside the grammar")


def table(text):
    """score[item][room] of a rule, or None when it is not a rule."""
    try:
        tree = ast.parse(text.strip(), mode="eval").body
        if len(text) > 400 or sum(isinstance(x, ast.expr) for x in ast.walk(tree)) > BIGGEST:
            return None
        with np.errstate(all="ignore"):
            got = np.broadcast_to(np.asarray(value(tree), float), (FULL + 1, FULL + 1))
        return np.where(np.isfinite(got), got, -1e300)
    except (ValueError, SyntaxError, RecursionError, MemoryError, TypeError):
        return None


def instances(seed, count):
    """Weibull sizes, shape 3 and scale 45, as in FunSearch."""
    rng = np.random.default_rng(seed)
    return [
        np.clip(np.rint(45 * rng.weibull(3, ITEMS)), 1, FULL).astype(int).tolist()
        for _ in range(count)
    ]


def waste(score, sets):
    """Boxes used above the lower bound, as a share, mean over the instances. Ties go to the fullest box."""
    ranked = [sorted(range(i, FULL + 1), key=lambda r: (-score[i][r], r)) for i in range(FULL + 1)]
    out = []
    for items in sets:
        have, used = [0] * (FULL + 1), 0
        for i in items:
            for r in ranked[i]:
                if r == FULL or have[r]:
                    break
            if r == FULL:
                used += 1
            else:
                have[r] -= 1
            have[r - i] += 1 if r - i < FULL else 0
        low = -(-sum(items) // FULL)
        out.append(used / low - 1)
    return float(np.mean(out))


SEARCH, JUDGE = instances(SEED, 20), instances(SEED + 1, 100)
KNOWN = {}


def judge(text):
    if text not in KNOWN:
        t = table(text)
        KNOWN[text] = None if t is None else waste(t, SEARCH)
    return KNOWN[text]


START = ["-left", "-left ** 2", "item / room"]
TASK = f"""Items of size 1 to {FULL} arrive one by one and must be put in boxes of size {FULL}, without knowing the next items. The goal is to use as few boxes as possible.
For each item, every box where it fits gets a score, and the item goes to the box with the highest score. A new empty box (room = {FULL}) is always a candidate.
Write the score as ONE Python expression. Names allowed: item (size of the item), room (free space in the box before), left (room - item), full ({FULL}). Allowed: numbers, + - * / ** %, comparisons, "a if condition else b", min, max, abs, sqrt, log, exp.
"""


def prompt(parents):
    shown = "\n".join(f"{t}    wasted boxes: {100 * w:.3f} %" for t, w in parents)
    return f"{TASK}\nExpressions already tried, lower is better:\n{shown}\n\nPropose one new expression that wastes less. Think about which leftover sizes are hard to fill. Reply with the expression alone, on one line."


def clean(text):
    lines = [
        x.strip().strip("`").strip()
        for x in text.splitlines()
        if x.strip() and not x.strip().startswith("```")
    ]
    line = lines[-1] if lines else ""
    return re.sub(r"^(score|return|expression)\s*[:=]?\s*", "", line)


# ---------------------------------------------------------------- blind mutation of trees, no model
def leaf(rng):
    return rng.choice(
        [
            "item",
            "room",
            "left",
            "full",
            str(rng.choice([0, 1, 2, 3, 5, 10, 20, 30, 45, 0.5])),
            "left",
            "item",
        ]
    )


def tree(rng, depth):
    if depth == 0 or rng.random() < 0.25:
        return leaf(rng)
    a, b = tree(rng, depth - 1), tree(rng, depth - 1)
    r = rng.random()
    if r < 0.6:
        return f"({a} {rng.choice(['+', '-', '*', '/', '%'])} {b})"
    if r < 0.75:
        return f"{rng.choice(['min', 'max'])}({a}, {b})"
    if r < 0.85:
        return f"{rng.choice(['abs', 'sqrt', 'log', 'exp'])}({a})"
    return f"({a} if {leaf(rng)} {rng.choice(['<', '>', '<=', '=='])} {leaf(rng)} else {b})"


def mutate(parents, rng):
    """A random part of a parent replaced by a random tree, or by a part of another parent."""
    a = ast.parse(rng.choice(parents)[0], mode="eval")
    spots = [n for n in ast.walk(a) if isinstance(n, ast.expr)]
    spot = rng.choice(spots)
    if rng.random() < 0.3:
        other = [
            n
            for n in ast.walk(ast.parse(rng.choice(parents)[0], mode="eval"))
            if isinstance(n, ast.expr)
        ]
        new = rng.choice(other)
    else:
        new = ast.parse(tree(rng, 2), mode="eval").body

    class Swap(ast.NodeTransformer):
        def visit(self, node):
            return new if node is spot else super().generic_visit(node)

    return ast.unparse(Swap().visit(a))


# ---------------------------------------------------------------- the three arms
def search(arm, repeat, ask=None):
    rng = random.Random(f"{SEED}{arm}{repeat}")
    pool = {t: judge(t) for t in START}
    unusable, best = 0, []
    for step in range(ROUNDS):
        top = sorted(pool.items(), key=lambda x: x[1])[:10]
        jobs = []
        for k in range(WIDTH):
            some = sorted(rng.sample(top, min(4, len(top))), key=lambda x: -x[1]) if arm != "alone" else [(t, judge(t)) for t in START]  # fmt: skip
            jobs.append((some, 1000 * repeat + WIDTH * step + k))
        if arm == "blind":
            said = [mutate(some, rng) for some, _ in jobs]
        else:
            said = [clean(x) for x in ask([(prompt(some), n) for some, n in jobs])]
        for t in said:
            w = judge(t)
            if w is None:
                unusable += 1
            else:
                pool[t] = w
        best.append(min(pool.values()))
    found = min(pool, key=pool.get)
    return {"arm": arm, "repeat": repeat, "rule": found, "search": pool[found], "new": waste(table(found), JUDGE), "unusable": unusable, "different": len(pool), "best_by_round": best}  # fmt: skip


def discover(model, h):
    def ask(jobs):
        got = h.each(lambda j: h.ask(j[0], 200, 1.0, SEED + j[1]), jobs)
        return ["" if g["cut"] else g["text"] for g in got]

    rows = []
    for repeat in range(REPEATS):
        for arm in ("blind", "alone", "evolve"):
            start, before = time.time(), h.tokens
            r = search(arm, repeat, ask) | {"tokens": h.tokens - before}
            rows.append(r)
            print(arm, repeat, f"search {100 * r['search']:.3f} new {100 * r['new']:.3f} unusable {r['unusable']}", round(time.time() - start), "s", r["rule"][:150], flush=True)  # fmt: skip
    known = {t: {"search": judge(t), "new": waste(table(t), JUDGE)} for t in START}
    (ROOT / f"data/s6-discover-{model}.json").write_text(json.dumps({"data": "synthetic", "known": known, "runs": rows}, indent=1) + "\n", encoding="utf-8", newline="\n")  # fmt: skip


if __name__ == "__main__":
    H = Harness(sys.argv[1], "s6-" + sys.argv[2], slots=int(os.environ.get("AIS_PARALLEL", "16")))
    discover(sys.argv[1], H)
    print(H.asked, "answers used,", H.reused, "already known,", H.tokens, "tokens", flush=True)
    H.close()
