"""Collects real answers of a local model for s4/PROTOCOLE.md. One file per model and experiment. Raw answers stay in s4/raw, out of Git.

python s4/collect.py <name of the model> <experiment>
Any server that speaks the common "chat completions" format on 127.0.0.1:8091 will do: nothing here is tied to a model
family. Every answer carries its tokens in and out, and `cut` when the limit stopped it.
"""

import gzip
import json
import os
import random
import re
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "s2")]
URL, SEED = "http://127.0.0.1:8091/v1/chat/completions", 4042026
SLOTS = int(
    os.environ.get("AIS_PARALLEL", "16")
)  # requests in flight, as many as the server takes at once


LOCK, RAW = Lock(), ROOT / "s4" / "raw" / f"{'-'.join(sys.argv[1:]) or 'none'}.jsonl.gz"
RAW.parent.mkdir(exist_ok=True)


def ask(text, limit=400, temperature=0.0, seed=0, before=()):
    messages = [*before, {"role": "user", "content": text}]
    body = {"messages": messages, "max_tokens": limit, "temperature": temperature, "seed": seed, "chat_template_kwargs": {"enable_thinking": False}}  # fmt: skip
    call = urllib.request.Request(
        URL, json.dumps(body).encode(), {"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(call, timeout=600) as r:
        got = json.load(r)
    choice, usage = got["choices"][0], got["usage"]
    with (
        LOCK,
        gzip.open(RAW, "at", encoding="utf-8") as f,
    ):  # kept on this computer, to look again without asking again
        f.write(
            json.dumps(
                [
                    sys.argv[1:],
                    messages[-1]["content"][-400:],
                    choice["message"]["content"],
                    choice["finish_reason"],
                ]
            )
            + "\n"
        )
    return {"text": choice["message"]["content"] or "", "in": usage["prompt_tokens"], "out": usage["completion_tokens"], "cut": choice["finish_reason"] == "length"}  # fmt: skip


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


def classify(texts, codes, shown, i, look_again=False):
    """shown: [(text number, class)], the most useful last. Returns the class said (or None) and the tokens paid."""
    lines = "\n".join(f"- {texts[j]} => {codes[c]}" for j, c in shown)
    text = f"Customer messages already handled, each with its routing code:\n{lines or '(none yet)'}\n\nNew message: {texts[i]}\nWhich code fits the new message? Reply with one code only."
    g = ask(text, 200)
    paid, cut = g["in"] + g["out"], g["cut"]
    if look_again:
        before = [{"role": "user", "content": text}, {"role": "assistant", "content": g["text"]}]
        g = ask(
            "Check your answer again. Keep it if it is right, correct it if it is wrong. Reply with one code only.",
            200,
            before=before,
        )
        paid, cut = paid + g["in"] + g["out"], cut or g["cut"]
    found = [c for c in re.findall(r"[A-Z]\d\d", g["text"]) if c in codes]
    return (codes.index(found[-1]) if found else None), paid, cut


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
            cuts += cut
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
            cuts += cut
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

    def run(arm):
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
                said, paid, cut = classify(texts, codes, shown, t, use["V"])
            good = right_code(t)
            row = [int(said == good), paid, int(allowed), int(cut), 0]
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
        return {"arm": arm, "rows": rows}  # right, tokens, answered by the rule, cut, alarm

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


if __name__ == "__main__":
    globals()[sys.argv[2]](sys.argv[1], *sys.argv[3:])
