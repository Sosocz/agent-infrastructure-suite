"""Collects real answers of a local model for s4/PROTOCOLE.md. One file per model and experiment.
Raw answers stay in s4/raw/answers.sqlite, out of Git. A small sample goes first (`Harness.qualify`), see harness.py.

python s4/collect.py <name of the model> <experiment>
Any server that speaks the common "chat completions" format on 127.0.0.1:8091 will do: nothing here is tied to a model
family. Every answer carries its tokens in and out, and `cut` when the limit stopped it.
"""

import json
import os
import random
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "s2")]
from harness import Harness, Invalid

SEED, SAMPLE = 4042026, 40
SLOTS = int(
    os.environ.get("AIS_PARALLEL", "16")
)  # requests in flight, as many as the server takes at once
H = None  # set by the command line: answers kept, invalid runs stopped, interrupted runs resumed


def ask(text, limit=400, temperature=0.0, seed=0, before=(), again=0):
    return H.ask(text, limit, temperature, seed, before, again)


def write(name, value):
    text = json.dumps(value, ensure_ascii=False) + "\n"
    (ROOT / "data" / f"{name}.json").write_text(text, encoding="utf-8", newline="\n")


def each(function, jobs):
    start = time.time()
    with ThreadPoolExecutor(SLOTS) as pool:
        rows = list(pool.map(function, jobs))
    print(sys.argv[1:], len(rows), "jobs", round(time.time() - start), "s", flush=True)
    return rows


# ---------------------------------------------------------------- T1: the same memories, another reader
def reader(model):
    import importlib.util

    spec = importlib.util.spec_from_file_location("s3_collect", ROOT / "s3" / "collect_model.py")
    s3 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(s3)
    s3.write = lambda name, rows: write(f"s4-reader-{model}", rows)
    s3.ThreadPoolExecutor = lambda _: ThreadPoolExecutor(SLOTS)
    s3.credit(1200, "credit")


# ---------------------------------------------------------------- R1: a second look, or more answers, for the same tokens
VOTES, SIZE, EACH = 4, 900, 8


def last_value(text):
    """What follows the last "Answer:", without decoration."""
    found = re.findall(r"answer\s*:?\**\s*:?\s*(.+)", text, re.IGNORECASE)
    return re.sub(r"\s+", "", found[-1].strip().strip("`*. ")).replace('"', "'") if found else None


def review(model):
    tasks, seen = [], {}
    for t in json.loads((ROOT / "data/code-tasks.json").read_text("utf-8")):
        seen[t["function"]] = seen.get(t["function"], 0) + (len(t["code"]) + len(t["call"]) <= SIZE)
        if len(t["code"]) + len(t["call"]) <= SIZE and seen[t["function"]] <= EACH:
            tasks.append(t)

    def one(t):
        text = f"```python\n{t['code']}\n```\nWhat does `{t['call']}` return? Work it out step by step, briefly. Finish with one line: Answer: <the exact Python value>"
        got = [ask(text, 2000, 0.7, SEED + s) for s in range(VOTES)]
        first = [
            {"role": "user", "content": text},
            {"role": "assistant", "content": got[0]["text"]},
        ]
        again = ask(
            "Check your answer again. Keep it if it is right, correct it if it is wrong. Finish with one line: Answer: <the exact Python value>",
            2000,
            0.7,
            SEED + 99,
            first,
        )
        bad = lambda g: g["cut"] or last_value(g["text"]) is None
        for arm, answers in (("second look", (got[0], again)), ("more answers", got)):
            for g in answers:
                H.note(arm, bad(g))
        row = lambda g: {
            "said": last_value(g["text"]),
            "in": g["in"],
            "out": g["out"],
            "cut": g["cut"],
        }
        return {
            "id": t["id"],
            "truth": re.sub(r"\s+", "", t["answer"]).replace('"', "'"),
            "votes": [row(g) for g in got],
            "again": row(again),
            "sample": got[0]["text"][-200:],
        }

    sample = each(one, tasks[:: max(1, len(tasks) // 15)])
    arm = lambda rows, answers: [{"task": r["id"], "cut": any(a["cut"] for a in answers(r)), "unreadable": any(a["said"] is None for a in answers(r)),
                                  "tokens": sum(a["in"] + a["out"] for a in answers(r)), "right": answers(r)[-1]["said"] == r["truth"]} for r in rows]  # fmt: skip
    H.qualify({
        "arms": {"second look": arm(sample, lambda r: [r["votes"][0], r["again"]]), "more answers": arm(sample, lambda r: r["votes"])},
        "planned": len(tasks), "effect": 0.1, "settings": {k: {"limit": 2000, "temperature": 0.7} for k in ("second look", "more answers")},
    })  # fmt: skip
    H.planned = {
        "second look": 2 * len(tasks),
        "more answers": VOTES * len(tasks),
    }  # counted by answer
    write(f"s4-review-{model}", each(one, tasks))


# ---------------------------------------------------------------- shared by E2 and C1: real messages, opaque codes
def world(name, seed, classes=12):
    """Real customer messages in a random order, a code drawn at random for each meaning, neighbours by TF-IDF."""
    import numpy as np
    from sklearn.feature_extraction.text import TfidfVectorizer

    texts = json.loads((ROOT / f"data/{name}.json").read_text("utf-8"))["texts"]
    rng = random.Random(f"{SEED}{name}{seed}")
    names = [
        y for y in sorted(texts) if not (name == "clinc150" and y == "42")
    ]  # 42: out of scope, no single meaning
    codes = [
        f"{a}{b}"
        for a, b in zip(
            rng.sample("ABCDEFGHJKLMNPQRSTUVWXYZ", classes), rng.sample(range(10, 99), classes)
        )
    ]
    rows = [(t, c) for c, y in enumerate(rng.sample(names, classes)) for t in texts[y]]
    rng.shuffle(rows)
    m = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True).fit_transform([t for t, _ in rows])
    near = np.argsort(-(m @ m.T).toarray(), axis=1, kind="stable").tolist()
    return [t for t, _ in rows], [c for _, c in rows], codes, near, rng


def classify(texts, codes, shown, i, look_again=False, again=0):
    """shown: [(text number, class)], the most useful last. Returns the class said (None if no code fits), the tokens paid,
    and 0 for a usable answer, 1 for one cut by the limit, 2 for one that says neither a code nor none."""
    lines = "\n".join(f"- {texts[j]} => {codes[c]}" for j, c in shown)
    text = f"Customer messages already handled, each with its routing code:\n{lines or '(none yet)'}\n\nNew message: {texts[i]}\nWhich code fits the new message? Reply with one code only, or with the word none if no code fits."
    g = ask(text, 200, again=again)
    paid, cut = g["in"] + g["out"], g["cut"]
    if look_again:
        before = [{"role": "user", "content": text}, {"role": "assistant", "content": g["text"]}]
        g = ask(
            "Check your answer again. Keep it if it is right, correct it if it is wrong. Reply with one code only, or with the word none if no code fits.",
            200,
            before=before,
            again=again,
        )
        paid, cut = paid + g["in"] + g["out"], cut or g["cut"]
    found = [c for c in re.findall(r"[A-Z]\d\d", g["text"]) if c in codes]
    unread = not found and "none" not in g["text"].lower()
    return (codes.index(found[-1]) if found else None), paid, 1 if cut else 2 if unread else 0


# ---------------------------------------------------------------- E2: a memory that stores its own answers
def selfwritten(model, name="banking77", memory=150, steps=600, near_shown=8):
    texts, truth, codes, near, _ = world(name, "self")
    classes = len(codes)

    def spoil(c, q, rng):
        return c if rng.random() < q else rng.choice([x for x in range(classes) if x != c])

    def recall(stored, i):
        return [(j, stored[j]) for j in near[i] if j in stored and j != i][:near_shown][::-1]

    def probe(job):
        q, n = job
        rng = random.Random(f"{SEED}probe{q}{n}")
        pick = rng.sample(range(len(texts)), memory + 1)
        said, _, cut = classify(
            texts, codes, recall({j: spoil(truth[j], q, rng) for j in pick[1:]}, pick[0]), pick[0]
        )
        return {"q": q, "right": said == truth[pick[0]], "none": said is None, "cut": cut}

    def loop(job):
        start, v = job
        rng = random.Random(f"{SEED}loop{start}{v}")
        order = rng.sample(range(len(texts)), len(texts))
        stored = {j: spoil(truth[j], start, rng) for j in order[:memory]}
        rows, cuts = [], 0
        for t in range(steps):
            i = order[(memory + t) % len(order)]
            stored.pop(i, None)
            said, _, cut = classify(texts, codes, recall(stored, i), i)
            cuts += bool(cut)
            rows.append(int(said == truth[i]))
            stored[i] = truth[i] if rng.random() < v or said is None else said
            while len(stored) > memory:
                stored.pop(next(iter(stored)))
        return {"start": start, "verified": v, "right": rows, "cut": cuts}

    probes = each(probe, [(q, n) for q in (0, 0.2, 0.4, 0.6, 0.8, 1) for n in range(150)])
    loops = each(loop, [(s, v) for s in (1.0, 0.2) for v in (0, 0.05, 0.15, 0.4)])
    write(f"s4-self-{model}-{name}", {"probes": probes, "loops": loops})


# ---------------------------------------------------------------- M1: what to store when few answers are checked
def policy(model, name="banking77", start=40, room=150, steps=500):
    """Three ways to store, the same tasks and the same checks. An entry is (code, is it a copy of an own answer)."""
    texts, truth, codes, near, rng = world(name, "policy")
    order = rng.sample(range(len(texts)), len(texts))
    luck = [rng.random() for _ in range(steps)]

    def loop(job):
        way, v = job
        stored, rows, cuts = {j: (truth[j], False) for j in order[:start]}, [], 0
        for t in range(steps):
            i = order[(start + t) % len(order)]
            stored.pop(i, None)
            close = [j for j in near[i] if j in stored][:8]
            if way == "marked" and any(not stored[j][1] for j in close):
                close = [j for j in close if not stored[j][1]]
            said, _, cut = classify(texts, codes, [(j, stored[j][0]) for j in close][::-1], i)
            cuts += bool(cut)
            rows.append(int(said == truth[i]))
            if luck[t] < v or (way != "checked only" and said is not None):
                stored[i] = (truth[i], False) if luck[t] < v else (said, True)
            if len(stored) > room:
                copies = [j for j, (_, copy) in stored.items() if copy] if way == "marked" else []
                stored.pop(copies[0] if copies else next(iter(stored)))
        return {"policy": way, "verified": v, "right": rows, "cut": cuts}

    ways = ("everything", "marked", "checked only")
    write(f"s4-policy-{model}-{name}", each(loop, [(w, v) for w in ways for v in (0.05, 0.15)]))


# ---------------------------------------------------------------- C1: the whole chain, sixteen ways
ARMS = [f"{m}{v}{c}{k}" for m in "-M" for v in "-V" for c in "-C" for k in "-K"]
ARMS += [
    "MVCK again",
    "MVCk",
    "M-Ck",
]  # k: the alarm is armed only once the promise has been certified


def chain(model, name="banking77", seed="0", steps=300, change=150):
    from common import engine

    sentinel, frontier = engine("sentinel"), engine("frontier")
    texts, truth, codes, near, rng = world(name, f"chain{seed}")
    moved = rng.sample(range(len(codes)), 6)
    after = {a: b for a, b in zip(moved, moved[1:] + moved[:1])}
    revealed = [rng.random() < 0.5 for _ in range(steps)]
    right_code = lambda t: after.get(truth[t], truth[t]) if t >= change else truth[t]

    def run(arm, steps=steps):
        use = {x: x in arm for x in "MVCKk"}
        stored, guard, rows = {}, sentinel.Sentinel(0.3, 200), []
        armed, losses = use["K"], []
        past = []  # outcomes of the learned rule on verified tasks, whether or not it was allowed to answer
        for t in range(steps):
            close = [(j, stored[j]) for j in near[t] if j in stored][:8]
            votes = [c for _, c in close]
            top = max(votes, key=votes.count) if votes else None
            sure = top is not None and votes.count(top) >= 6
            allowed = (
                use["C"]
                and sure
                and len(past)
                and frontier.p_value(past.count(0), len(past), 0.2) <= 0.05
            )
            if allowed:
                said, paid, cut = top, 0, False
            else:
                shown = close[::-1] if use["M"] else list(stored.items())[-8:]
                said, paid, cut = classify(
                    texts, codes, shown, t, use["V"], again=int("again" in arm)
                )
                H.note(arm, cut)
            good = right_code(t)
            row = [int(said == good), paid, int(allowed), int(cut == 1), 0, int(cut == 2)]
            if revealed[t]:
                if sure:
                    past.append(int(top == good))
                stored[t] = good
                losses.append(int(said != good))
                if use["k"] and not armed:
                    armed = frontier.p_value(sum(losses), len(losses), 0.3) <= 0.05
                elif armed and guard.see(float(said != good)):
                    row[4] = 1
                    stored = dict(list(stored.items())[-8:])
                    guard, past, losses, armed = sentinel.Sentinel(0.3, 200), [], [], use["K"]
            rows.append(row)
        return {"arm": arm, "rows": rows}  # right, tokens, answered by the rule, cut, alarm, unread

    def skill(n):
        """Eight right memories of the same meaning at hand: does the model use them?"""
        same = [j for j in near[n] if j != n][:8]
        return classify(texts, codes, [(j, truth[j]) for j in same][::-1], n)[0] == truth[n]

    known = each(skill, range(steps, steps + SAMPLE))
    sample = each(lambda arm: run(arm, SAMPLE), ARMS)
    H.qualify({
        "arms": {x["arm"]: [{"task": t, "cut": r[3], "unreadable": r[5], "tokens": r[1], "right": r[0]} for t, r in enumerate(x["rows"])] for x in sample},
        "planned": steps, "max_invalid": 0.02, "skills": {"use right memories": {"right": sum(known), "asked": SAMPLE, "needed": 0.7}},
        "repeat": H.noise([f"Reply with the word {w} only." for w in codes], limit=20),
        "settings": {x["arm"]: {"limit": 200, "temperature": 0.0, "tasks": seed} for x in sample},
    })  # fmt: skip
    write(f"s4-chain-{model}-{name}-{seed}", each(run, ARMS))


# ---------------------------------------------------------------- L1: which price is out of date
def prices(rng):
    names = rng.sample(
        [
            "anchor",
            "basket",
            "candle",
            "drawer",
            "easel",
            "funnel",
            "gasket",
            "hammer",
            "inkwell",
            "jigsaw",
            "kettle",
            "ladder",
            "magnet",
            "needle",
            "oilcan",
            "pulley",
            "quiver",
            "ribbon",
            "saddle",
            "trowel",
            "urn",
            "valve",
            "wrench",
            "zipper",
        ],
        24,
    )
    true = {n: rng.randrange(11, 99) for n in names}
    stale = rng.sample(names, 2)
    note = true | {n: rng.choice([x for x in range(11, 99) if x != true[n]]) for n in stale}
    return names, true, stale, note


def total(note, group):
    """The model adds up the prices it finds in its notes. Only right or wrong comes back."""
    listed = "\n".join(f"{n}: {p}" for n, p in note.items())
    g = ask(
        f"Price list:\n{listed}\n\nWhat is the total price of: {', '.join(group)}? Add them one by one, briefly. Finish with: Total: <number>",
        400,
    )
    found = re.findall(r"total\D{0,12}(\d+)", g["text"], re.IGNORECASE)
    return (int(found[-1]) if found else None), g["in"] + g["out"], g["cut"]


def stale(model, episodes=40, largest=8):
    from common import engine

    locate = engine("locate")

    def calibrate(n):
        rng = random.Random(f"{SEED}rates{n}")
        names, true, bad, note = prices(rng)
        clean = [x for x in names if x not in bad]
        group = (
            rng.sample(clean, rng.randrange(4, largest + 1))
            if n % 2
            else [bad[0], *rng.sample(clean, rng.randrange(3, largest))]
        )
        said, _, cut = total(note, group)
        return {
            "holds_stale": n % 2 == 0,
            "failed": said != sum(true[x] for x in group),
            "cut": cut,
        }

    rates = each(calibrate, range(120))
    share = lambda h: (
        (sum(r["failed"] for r in rates if r["holds_stale"] == h) + 1)
        / (sum(r["holds_stale"] == h for r in rates) + 2)
    )
    detect, noise = share(True), share(False)

    def episode(n):
        rng = random.Random(f"{SEED}episode{n}")
        names, true, bad, note = prices(rng)
        state, paid, cuts = locate.Locate(24, 3, detect, noise), 0, 0
        for t in range(1, 81):
            group = [names[i] for i in state.next_group(largest)[0]]
            said, tokens, cut = total(note, group)
            paid, cuts = paid + tokens, cuts + cut
            state.see([names.index(x) for x in group], said != sum(true[x] for x in group))
            v = state.verdict()
            if len(v["stale"]) + len(v["fresh"]) == 24:
                break
        alone, alone_paid = [], 0  # one question per memory
        for x in names:
            said, tokens, cut = total(note, [x])
            alone_paid, cuts = alone_paid + tokens, cuts + cut
            if said != true[x]:
                alone.append(x)
        return {
            "tasks": t,
            "tokens": paid,
            "right": sorted(names[i] for i in v["stale"]) == sorted(bad),
            "done": len(v["stale"]) + len(v["fresh"]) == 24,
            "alone_right": sorted(alone) == sorted(bad),
            "alone_tokens": alone_paid,
            "cut": cuts,
        }

    write(
        f"s4-stale-{model}",
        {
            "detect": detect,
            "noise": noise,
            "rates": rates,
            "episodes": each(episode, range(episodes)),
        },
    )


# ---------------------------------------------------------------- L2, exploratory: failure rates by size of group
def stale2(model, episodes=16, sizes=5, cap=60):
    """Written after L1 failed: long sums fail even with right notes. The engine now knows the rate of each size."""
    from common import engine

    locate = engine("locate")

    def calibrate(job):
        size, holds, _ = job
        rng = random.Random(f"{SEED}rates2{job}")
        names, true, bad, note = prices(rng)
        group = rng.sample([x for x in names if x not in bad], size - holds) + bad[:holds]
        return size, holds, total(note, group)[0] != sum(true[x] for x in group)

    rates = each(
        calibrate, [(s, h, n) for s in range(1, sizes + 1) for h in (0, 1) for n in range(24)]
    )
    share = lambda s, h: (sum(f for a, b, f in rates if (a, b) == (s, h)) + 0.5) / 25
    detect, noise = (
        [share(s, 1) for s in range(1, sizes + 1)],
        [share(s, 0) for s in range(1, sizes + 1)],
    )

    def episode(n):
        rng = random.Random(f"{SEED}episode2{n}")
        names, true, bad, note = prices(rng)
        state, paid = locate.Locate(24, 3, detect, noise), 0
        for t in range(1, cap + 1):
            group = [names[i] for i in state.next_group(sizes)[0]]
            said, tokens, _ = total(note, group)
            paid += tokens
            state.see([names.index(x) for x in group], said != sum(true[x] for x in group))
            v = state.verdict()
            if len(v["stale"]) + len(v["fresh"]) == 24:
                break
        done = len(v["stale"]) + len(v["fresh"]) == 24
        return {
            "tasks": t,
            "tokens": paid,
            "done": done,
            "right": sorted(names[i] for i in v["stale"]) == sorted(bad),
        }

    write(
        f"s4-stale2-{model}",
        {"detect": detect, "noise": noise, "episodes": each(episode, range(episodes))},
    )


# ---------------------------------------------------------------- L3, exploratory: which skill fails, and what if code adds up
PARTS = (1, 2, 4, 8, 12)


def looked_up(note, group):
    """The model only reads its notes. Returns {name: price} as it says them."""
    listed = "\n".join(f"{n}: {p}" for n, p in note.items())
    g = ask(
        f"Price list:\n{listed}\n\nCopy the prices of: {', '.join(group)}. One line each, like name: price. Nothing else.",
        200,
    )
    H.note("search", g["cut"])
    return {
        n.lower(): int(p) for n, p in re.findall(r"([a-z]+)\W{1,6}(\d+)", g["text"], re.IGNORECASE)
    }, g["in"] + g["out"]


def split(model, episodes=30, each_part=40, largest=12):
    from common import engine

    locate = engine("locate")

    def part(job):
        """The same group and right notes, three ways: read, add given numbers, do both."""
        size, n = job
        rng = random.Random(f"{SEED}split{size}{n}")
        names, true, _, _ = prices(rng)
        group = rng.sample(names, size)
        read, _ = looked_up(true, group)
        g = ask(
            f"What is {' + '.join(str(true[x]) for x in group)}? Add step by step, briefly. Finish with: Total: <number>",
            400,
        )
        found = re.findall(r"total\D{0,12}(\d+)", g["text"], re.IGNORECASE)
        good = sum(true[x] for x in group)
        return {
            "size": size,
            "read": all(read.get(x) == true[x] for x in group),
            "added": bool(found) and int(found[-1]) == good,
            "both": total(true, group)[0] == good,
        }

    parts = each(part, [(s, n) for s in PARTS for n in range(each_part)])
    rate = {
        k: {s: mean_of([p[k] for p in parts if p["size"] == s]) for s in PARTS}
        for k in ("read", "added", "both")
    }
    write(f"s4-split-{model}", {"rates": rate, "episodes": []})
    big = [p["read"] for p in parts if p["size"] >= 8]
    H.qualify({"arms": {"search": [{"task": n, "cut": 0, "unreadable": 0, "tokens": 250, "right": int(p["read"])} for n, p in enumerate(parts)]},
               "planned": episodes * 40, "skills": {"read up to twelve notes": {"right": sum(big), "asked": len(big), "needed": 0.9}}})  # fmt: skip
    # noise: a misread note. Smoothed, never decreasing with the size.
    noise, last = [], 0.0
    for size in range(1, largest + 1):
        known = min(s for s in PARTS if s >= size)
        last = max(
            last, (sum(not p["read"] for p in parts if p["size"] == known) + 0.5) / (each_part + 1)
        )
        noise.append(last)
    detect = [0.98] * largest

    def episode(n):
        rng = random.Random(f"{SEED}episode3{n}")
        names, true, bad, note = prices(rng)
        state, paid = locate.Locate(24, 3, detect, noise), 0

        def failed(group):
            read, tokens = looked_up(
                note, group
            )  # code adds up what the model read; only right or wrong comes back
            return sum(read.get(x, 0) for x in group) != sum(true[x] for x in group), tokens

        for t in range(1, 61):
            group = [names[i] for i in state.next_group(largest)[0]]
            wrong, tokens = failed(group)
            paid += tokens
            state.see([names.index(x) for x in group], wrong)
            v = state.verdict()
            if len(v["stale"]) + len(v["fresh"]) == 24:
                break
        alone = [failed([x]) for x in names]
        return {"tasks": t, "tokens": paid, "done": len(v["stale"]) + len(v["fresh"]) == 24, "right": sorted(names[i] for i in v["stale"]) == sorted(bad),
                "alone_right": sorted(x for x, (w, _) in zip(names, alone) if w) == sorted(bad), "alone_tokens": sum(k for _, k in alone)}  # fmt: skip

    write(
        f"s4-split-{model}",
        {"rates": rate, "noise": noise, "episodes": each(episode, range(episodes))},
    )


def mean_of(x):
    return round(sum(x) / len(x), 4)


if __name__ == "__main__":
    H = Harness(sys.argv[1], "-".join(sys.argv[2:]), slots=SLOTS)
    try:
        globals()[sys.argv[2]](sys.argv[1], *sys.argv[3:])
    except Invalid as why:
        print("STOPPED", *sys.argv[1:], why, flush=True)
    print(H.asked, "answers used,", H.reused, "already known,", H.tokens, "tokens", flush=True)
    H.close()
