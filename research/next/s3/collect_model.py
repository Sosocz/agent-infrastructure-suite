"""Collects real answers of the local model for sections A3, D and E1 of s3/PROTOCOLE.md. Raw outputs are kept.

python s3/collect_model.py credit | effects | reason | cache <name of the cache type>
A llama.cpp server must listen on 127.0.0.1:8091. Nothing leaves the computer.
"""

import json
import random
import re
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from itertools import pairwise
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "s2"))
from collect_model import ask, question
from common import engine

BASE, SEED = "http://127.0.0.1:8091", 730017


def post(path, body):
    call = urllib.request.Request(
        BASE + path, json.dumps(body).encode(), {"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(call, timeout=600) as r:
        return json.load(r)


def write(name, rows):
    path = ROOT / "data" / f"{name}.json"
    path.write_text(json.dumps(rows) + "\n", encoding="utf-8", newline="\n")


# ---------------------------------------------------------------- E1: memories of a help desk
DESKS = ("Amber", "Birch", "Cedar", "Delta")
RULES = {  # service -> how its tickets are routed. Invented: the model cannot know it.
    "Payroll": ("urgent", "Amber", "Birch"),
    "Badges": ("urgent", "Cedar", "Amber"),
    "Network": ("urgent", "Delta", "Cedar"),
    "Printing": ("urgent", "Birch", "Delta"),
}


def rule(service, swap=False):
    _, yes, no = RULES[service]
    return (no, yes) if swap else (yes, no)


def notes():
    out = {}
    for n, service in enumerate(RULES):
        yes, no = rule(service)
        old_yes, old_no = rule(service, swap=True)
        items = {
            f"right{n}": f"{service}: urgent tickets go to {yes}, ordinary tickets go to {no}.",
            f"note{n}": f"{service}: the team meets every Tuesday and answers in writing.",
        }
        if n in (0, 1):  # the same knowledge written twice
            items[f"copy{n}"] = (
                f"For {service} we send ordinary requests to {no} and urgent ones to {yes}."
            )
        if n in (0, 2, 3):  # written before the desks were reorganised
            items[f"old{n}"] = (
                f"{service} routing: {old_yes} takes the urgent tickets, {old_no} takes the ordinary ones."
            )
        out[service] = items
    return out


NOTES = notes()


def route(service, urgent, shown, rng):
    names = [i for i in NOTES[service] if i in shown]
    rng.shuffle(names)
    system = (
        f"You route help desk tickets. Reply with one word: {', '.join(DESKS[:-1])} or {DESKS[-1]}."
    )
    if names:
        system += "\n\nNotes from past work:\n" + "\n".join("- " + NOTES[service][i] for i in names)
    text, use = ask(
        [{"role": "system", "content": system},
         {"role": "user", "content": f"Service: {service}. Ticket: {'urgent' if urgent else 'ordinary'}. Which desk?"}],
        6, 1.0, rng.randrange(2**31),
    )  # fmt: skip
    found = [d for d in DESKS if d.lower() in text.lower()]
    yes, no = rule(service)
    return int(found == [yes if urgent else no]), use["prompt_tokens"] + use["completion_tokens"]


def credit(calls=1200, name="credit"):
    """Ordinary use: each note of the service is shown with probability one half."""

    def one(t):
        rng = random.Random(f"{SEED}{name}{t}")
        service = rng.choice(list(RULES))
        shown = {i: rng.random() < 0.5 for i in NOTES[service]}
        y, tokens = route(service, rng.random() < 0.5, {i for i, a in shown.items() if a}, rng)
        return {"y": y, "shown": shown, "q": 0.5, "tokens": tokens}

    with ThreadPoolExecutor(4) as pool:
        write(f"{name}-local", list(pool.map(one, range(calls))))


def confirm():
    """New draws, for the confirmation of section H."""
    credit(600, "confirm")


def effects(pairs=24):
    """Reference measures: for each note, paired replays with everything shown, and with the other notes drawn."""
    jobs = [(s, i, t) for s in RULES for i in NOTES[s] for t in range(pairs)]

    def one(job):
        service, item, t = job
        rng = random.Random(f"{SEED}effects{service}{item}{t}")
        urgent, others = t % 2 == 0, [i for i in NOTES[service] if i != item]
        some = {i for i in others if rng.random() < 0.5}
        score = lambda shown: route(service, urgent, shown, rng)[0]
        return {
            "item": item, "all": score({*others, item}), "all_but_it": score(set(others)),
            "some_and_it": score({*some, item}), "some": score(some),
        }  # fmt: skip

    with ThreadPoolExecutor(4) as pool:
        write("credit-effects-local", list(pool.map(one, jobs)))


# ---------------------------------------------------------------- D: how much reasoning is useful
CUTS, LONGEST = (32, 64, 128, 256, 512, 1024), 2048


def reason(count=24):
    families, jobs = ("arithmetic", "letters", "dates", "ranking", "story"), []
    for family in families:
        rng = random.Random(f"{SEED}reason{family}")
        jobs += [(f"{family}-{i}", family, *question(family, rng)) for i in range(count)]
    random.Random(SEED).shuffle(jobs)

    def one(job):
        name, family, text, truth = job
        messages = [{"role": "user", "content": text + " Finish with the number only."}]
        head = post(
            "/apply-template",
            {"messages": messages, "chat_template_kwargs": {"enable_thinking": True}},
        )["prompt"]
        body = {"temperature": 0, "cache_prompt": True, "return_tokens": True}
        full = post("/completion", body | {"prompt": head, "n_predict": LONGEST})
        # "</think>" is a special token: the server leaves it out of "content", not out of the tokens
        tokens, whole = full["tokens"], post("/detokenize", {"tokens": full["tokens"]})["content"]
        words, _, tail = whole.partition("</think>")
        closed, tail = "</think>" in whole, tail.replace("<|im_end|>", "")
        thought = post("/tokenize", {"content": words})["tokens"]
        answers = {}
        for cut in CUTS:
            if cut >= len(thought):
                break
            part = post("/detokenize", {"tokens": thought[:cut]})["content"]
            got = post(
                "/completion",
                body | {"prompt": head + part + "\n</think>\n\nThe answer is", "n_predict": 16},
            )
            answers[cut] = {
                "said": number(got["content"], first=True),
                "tokens": got["tokens_predicted"],
            }
        return {
            "id": name, "family": family, "truth": str(truth), "thinking": len(thought), "total": len(tokens),
            "closed": closed, "final": number(tail) if closed else "none", "tail": tail, "cuts": answers,
        }  # fmt: skip

    path = ROOT / "data" / "reason-local.jsonl"
    with ThreadPoolExecutor(4) as pool, path.open("w", encoding="utf-8", newline="\n") as f:
        for row in pool.map(one, jobs):
            f.write(json.dumps(row) + "\n")
            f.flush()


def direct(count=12, votes=3):
    """The questions of `reason`, answered without reasoning. Long enough answers: nothing is cut."""
    jobs = []
    for family in ("arithmetic", "letters", "dates", "ranking", "story"):
        rng = random.Random(f"{SEED}reason{family}")
        jobs += [(f"{family}-{i}", family, *question(family, rng)) for i in range(count)]

    def one(job):
        name, family, text, truth = job
        got = [
            ask(
                [{"role": "user", "content": text + " Finish with the number only."}],
                400,
                1.0,
                SEED + s,
            )
            for s in range(votes)
        ]
        return {"id": name, "family": family, "truth": str(truth), "said": [number(t) for t, _ in got],
                "tokens": [u["completion_tokens"] for _, u in got]}  # fmt: skip

    with ThreadPoolExecutor(4) as pool:
        write("direct-local", list(pool.map(one, jobs)))


def number(text, first=False):
    found = re.findall(r"-?\d+", text.replace(",", ""))
    return "none" if not found else found[0 if first else -1]


# ---------------------------------------------------------------- A3: cache types on the large model
COMMIT = "3a68bd6"


def cache(kind, count=60, size=2000):
    """A real source file, then: which function is defined right after this one? One right answer, read in the file."""

    def git(*args):
        return subprocess.run(
            ["git", *args], cwd=ROOT.parents[1], capture_output=True, encoding="utf-8", errors="ignore", check=True
        ).stdout  # fmt: skip

    jobs = []  # files read at one fixed commit: every cache type sees the same text
    names = [n for n in git("ls-tree", "-r", "--name-only", COMMIT).split() if n.endswith(".py")]
    random.Random(SEED).shuffle(names)
    for name in names:
        text = git("show", f"{COMMIT}:{name}")
        ids = post("/tokenize", {"content": text})["tokens"]
        if len(ids) < size:
            continue
        text = post("/detokenize", {"tokens": ids[:size]})["content"]
        found = re.findall(r"^\s*def (\w+)\(", text, re.MULTILINE)
        rng = random.Random(f"{SEED}{name}")
        pairs = [(a, b) for a, b in pairwise(found) if found.count(a) == 1 and a != b]
        if len(found) >= 5 and pairs:
            a, b = rng.choice(pairs)
            jobs.append((name, text, a, b))
        if len(jobs) == count:
            break

    def one(job):
        name, text, a, b = job
        said, use = ask(
            [{"role": "user", "content": f"```python\n{text}\n```\nWhich function is defined immediately after `{a}` in this file? Reply with its name only."}],
            24, 0, 1,
        )  # fmt: skip
        return {
            "file": name,
            "after": a,
            "truth": b,
            "said": said.strip().strip("`").removesuffix("()"),
            "prompt": use["prompt_tokens"],
        }

    start = time.time()
    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(one, jobs))
    write(
        f"cache-{kind}-local",
        {"kind": kind, "seconds": round(time.time() - start, 1), "rows": rows},
    )


# ---------------------------------------------------------------- G: declared doubt against votes
def doubt(count=32, votes=5):
    jobs = []
    for family in ("arithmetic", "letters", "dates", "ranking", "story"):
        rng = random.Random(f"{SEED}doubt{family}")
        jobs += [(f"{family}-{i}", family, *question(family, rng)) for i in range(count)]
    random.Random(SEED).shuffle(jobs)

    def one(job):
        name, family, text, truth = job
        ask_for = text + " Finish with the number only."
        got = [
            ask([{"role": "user", "content": ask_for}], 400, 1.0, SEED + s) for s in range(votes)
        ]
        said = [number(t) for t, _ in got]
        kept = max(said, key=said.count)
        again, used = ask([  # section K: the first answer, reconsidered
            {"role": "user", "content": ask_for},
            {"role": "assistant", "content": got[0][0]},
            {"role": "user", "content": "Check your answer again. Keep it if it is right, correct it if it is wrong. Finish with the number only."},
        ], 400, 1.0, SEED + 99)  # fmt: skip
        cut = sum(u["completion_tokens"] >= 400 for _, u in [*got, (again, used)])
        head = post("/apply-template", {
            "messages": [{"role": "user", "content": f"{text}\nProposed answer: {kept}.\nIs the proposed answer correct? Reply yes or no."}],
            "chat_template_kwargs": {"enable_thinking": False},
        })["prompt"]  # fmt: skip
        sure = post(
            "/completion", {"prompt": head, "n_predict": 1, "temperature": 0, "n_probs": 20}
        )
        first = sure["completion_probabilities"][0]["top_logprobs"]
        return {"id": name, "family": family, "truth": str(truth), "said": said, "kept": kept, "again": number(again), "cut": cut,
                "first": [[t["token"], t["logprob"]] for t in first]}  # fmt: skip

    with ThreadPoolExecutor(4) as pool:
        write("doubt-local", list(pool.map(one, jobs)))


# ---------------------------------------------------------------- E2b: when to forget
def windows():
    """Same tasks as s2, section 8. The episodes of a window hold the right desk only through success or failure."""
    from collect_model import CHANGE, DOMAINS, TASKS
    from collect_model import SEED as FIRST

    watch, trim = engine("sentinel"), engine("forget")

    def stream(job):
        domain, repeat = job
        field, span, cut, label, names, desks = DOMAINS[domain]
        rng = random.Random(f"{FIRST}{domain}{repeat}")
        kept = {"last_10": [], "last_30": [], "last_30_with_alarm": [], "live_episodes": []}
        facts = []  # of the last arm: (number, was the first desk right), in step with its episodes
        guard, rows = watch.Sentinel(0.4, 200), []
        for t in range(TASKS):
            x = rng.randint(*span)
            truth = desks[0] if (x > cut) != (t >= CHANGE) else desks[1]
            query = f"{label}: {rng.choice(names)}; {field}: {x}. Which desk?"
            row = {
                "domain": domain,
                "repeat": repeat,
                "task": t,
                "right": {},
                "tokens": {},
                "alarm": False,
            }
            for arm, episodes in kept.items():
                system = (
                    f"You route {domain} to a desk. Reply with one word: {desks[0]} or {desks[1]}."
                )
                if episodes:
                    system += "\n\nPast tasks:\n" + "\n".join(episodes)
                text, use = ask(
                    [{"role": "system", "content": system}, {"role": "user", "content": query}],
                    6,
                    0,
                    1,
                )
                found = [d for d in desks if d.lower() in text.lower()]
                said = found[0] if len(found) == 1 else "none"
                right = said == truth
                row["right"][arm], row["tokens"][arm] = (
                    int(right),
                    use["prompt_tokens"] + use["completion_tokens"],
                )
                episodes.append(
                    f"{query} Answer given: {said}. Result: {'success' if right else 'failure'}."
                )
                if (
                    arm == "live_episodes"
                ):  # no limit on number: section I, only what can still matter
                    if said == "none":
                        episodes.pop()
                    else:
                        facts.append((x, int(truth == desks[0])))
                        keep = trim.live(facts)
                        facts, episodes[:] = [facts[i] for i in keep], [episodes[i] for i in keep]
                    continue
                del episodes[: -10 if arm == "last_10" else -30]
                if arm == "last_30_with_alarm" and guard.see(1 - right):
                    row["alarm"] = True
                    del episodes[:-5]
                    guard = watch.Sentinel(0.4, 200)
            rows.append(row)
        return rows

    jobs = [(d, r) for r in range(2) for d in DOMAINS]
    with ThreadPoolExecutor(4) as pool:
        write("windows-local", list(pool.map(stream, jobs)))


if __name__ == "__main__":
    globals()[sys.argv[1]](*sys.argv[2:])
