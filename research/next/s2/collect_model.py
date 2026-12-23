"""Collects real answers of a local model for sections 4 and 8 of the protocol. Resumable, raw outputs kept.

python s2/collect_model.py votes|memory [memory_instruction.py]

A llama.cpp server must listen on 127.0.0.1:8091. The official ReasoningBank prompt (Apache-2.0, commit ed80611) is read
from the given file and recorded by its SHA-256, not copied here.
"""

import ast
import hashlib
import json
import random
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common import engine

URL, SEED, SAMPLES = "http://127.0.0.1:8091/v1/chat/completions", 910023, 9


def ask(messages, tokens, temperature, seed):
    body = {
        "messages": messages,
        "max_tokens": tokens,
        "temperature": temperature,
        "seed": seed,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    call = urllib.request.Request(
        URL, json.dumps(body).encode(), {"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(call, timeout=300) as r:
        got = json.load(r)
    return got["choices"][0]["message"]["content"], got["usage"]


# ---------------------------------------------------------------- votes
def question(family, rng):
    if family == "arithmetic":
        a, b, c = rng.randint(120, 989), rng.randint(13, 98), rng.randint(100, 999)
        return f"What is {a} * {b} - {c}?", a * b - c
    if family == "letters":
        text = "".join(rng.choice("aabceilnorst") for _ in range(rng.randint(14, 26)))
        letter = rng.choice(text)
        return f'How many times does the letter "{letter}" appear in "{text}"?', text.count(letter)
    if family == "dates":
        day, n = date(2026, 1, 1) + timedelta(rng.randint(0, 300)), rng.randint(40, 400)
        return f"Which day of the month (1 to 31) is it {n} days after {day:%d %B %Y}?", (
            day + timedelta(n)
        ).day
    if family == "ranking":
        xs, k = rng.sample(range(100, 999), 13), rng.randint(4, 9)
        return (
            f"Give the element at position {k} once this list is sorted in ascending order: {xs}",
            sorted(xs)[k - 1],
        )
    a, b, c, d = (
        rng.randint(12, 48),
        rng.randint(3, 9),
        rng.randint(11, 39),
        rng.randint(5, 40),
    )  # story, reserved
    return (
        f"A depot holds {a} crates of {c} parts. {b} crates are sent away, then {d} parts are found broken in the rest "
        "and thrown away. How many good parts remain in the depot?"
    ), (a - b) * c - d


def votes():
    path = ROOT / "data" / "votes-local.jsonl"
    done = (
        {json.loads(x)["id"] for x in path.read_text(encoding="utf-8").splitlines()}
        if path.exists()
        else set()
    )
    jobs = []
    for family, count in (
        ("arithmetic", 60),
        ("letters", 60),
        ("dates", 60),
        ("ranking", 60),
        ("story", 60),
    ):
        rng = random.Random(f"{SEED}{family}")
        jobs += [(f"{family}-{i}", family, *question(family, rng)) for i in range(count)]
    random.Random(SEED).shuffle(jobs)

    def one(job):
        name, family, text, truth = job
        said, tokens = [], 0
        for s in range(SAMPLES):
            answer, use = ask(
                [{"role": "user", "content": text + " Answer with the number only."}],
                12,
                1.0,
                SEED + s,
            )
            numbers = re.findall(r"-?\d+", answer.replace(",", ""))
            said.append(numbers[-1] if numbers else "none")
            tokens += use["completion_tokens"]
        return {
            "id": name,
            "family": family,
            "truth": str(truth),
            "answers": said,
            "completion_tokens": tokens,
        }

    with ThreadPoolExecutor(4) as pool, path.open("a", encoding="utf-8", newline="\n") as f:
        for row in pool.map(one, [j for j in jobs if j[0] not in done]):
            f.write(json.dumps(row) + "\n")
            f.flush()


# ---------------------------------------------------------------- memory
TASKS, CHANGE, EVERY, TOP = 100, 50, 5, 3
DOMAINS = {
    "invoices": (
        "amount in euros",
        (100, 900),
        500,
        "supplier",
        ("Arden", "Bolt", "Crest"),
        ("North", "South"),
    ),
    "parcels": (
        "weight in grams",
        (200, 1800),
        1000,
        "carrier",
        ("Dune", "Elm", "Fjord"),
        ("Red", "Blue"),
    ),
}


def words(text):
    return set(re.findall(r"[a-z]{3,}", text.lower()))


def nearest(bank, query):
    q = words(query)
    score = lambda item: len(q & words(item)) / (len(q) * len(words(item)) or 1) ** 0.5
    return sorted(bank, key=score, reverse=True)[:TOP]  # stable: oldest first among equals


def stream(domain, repeat, official):
    field, span, cut, label, names, desks = DOMAINS[domain]
    rng, life = random.Random(f"{SEED}{domain}{repeat}"), engine("skill_lifecycle").Lesson(0.05, 50)
    banks, episodes, rows, archive = {"bank": [], "life": []}, [], [], []
    audits = random.Random(f"audit{domain}{repeat}")

    def choose(query, memory):
        system = f"You route {domain} to a desk. Reply with one word: {desks[0]} or {desks[1]}."
        if memory:
            system += "\n\n" + memory
        text, use = ask(
            [{"role": "system", "content": system}, {"role": "user", "content": query}], 6, 0, 1
        )
        found = [d for d in desks if d.lower() in text.lower()]
        return (found[0] if len(found) == 1 else "none"), use["prompt_tokens"] + use[
            "completion_tokens"
        ]

    def lessons(items, query):
        return (
            "Memory items learned from past tasks:\n\n" + "\n\n".join(nearest(items, query))
            if items
            else ""
        )

    for t in range(TASKS):
        x = rng.randint(*span)
        high = (x > cut) != (t >= CHANGE)
        truth = desks[0] if high else desks[1]
        query = f"{label}: {rng.choice(names)}; {field}: {x}. Which desk?"
        past = "Past tasks:\n" + "\n".join(episodes[-10:]) if episodes else ""
        said = {
            "none": choose(query, ""),
            "raw": choose(query, past),
            "bank": choose(query, lessons(banks["bank"], query)),
            "life": choose(query, lessons(banks["life"], query)),
        }
        right = {k: int(a == truth) for k, (a, _) in said.items()}
        used = life.state == "promoted"
        paired = life.audit_all() or audits.random() < 0.2
        event = life.observe(right["life"], right["none"]) if paired else None
        rows.append(
            {
                "domain": domain,
                "repeat": repeat,
                "task": t,
                "right": right | {"controlled": right["life"] if used else right["none"]},
                "tokens": {k: n for k, (_, n) in said.items()}
                | {
                    "controlled": (said["life"][1] if used or paired else 0)
                    + (0 if used and not paired else said["none"][1])
                },
                "in_use": used,
                "event": event,
            }
        )
        episodes.append(
            f"{query} Answer given: {said['none'][0]}. Result: {'success' if right['none'] else 'failure'}."
        )
        if event == "retired":
            archive.append(banks["life"])
            banks["life"] = []
        if (t + 1) % EVERY == 0:
            for k in banks:
                shown = "\n".join(
                    f"Trajectory {i + 1}: {e}" for i, e in enumerate(episodes[-EVERY:])
                )
                text, use = ask(
                    [
                        {"role": "system", "content": official},
                        {
                            "role": "user",
                            "content": f"Query: route {domain} to the right desk.\n\n{shown}",
                        },
                    ],
                    260,
                    0,
                    1,
                )
                banks[k] += [
                    m.strip()
                    for m in re.split(r"(?m)^# Memory Item.*$", text.replace("```", ""))[1:]
                    if m.strip()
                ]
                rows[-1]["tokens"][{"bank": "bank", "life": "controlled"}[k]] += use["total_tokens"]
                if k == "bank" and not archive:
                    banks["life"] = list(
                        banks["bank"]
                    )  # identical inputs, temperature 0: one call serves both
                    rows[-1]["tokens"]["controlled"] += use["total_tokens"]
                    break
    return {"rows": rows, "bank": banks["bank"], "life": banks["life"], "archive": archive}


def memory(source):
    raw = Path(source).read_bytes()
    prompts = {
        n.targets[0].id: n.value.value for n in ast.parse(raw).body if isinstance(n, ast.Assign)
    }
    jobs = [(d, r) for r in range(2) for d in DOMAINS]
    with ThreadPoolExecutor(4) as pool:
        got = list(pool.map(lambda j: stream(*j, prompts["PARALLEL_SI"]), jobs))
    out = {"prompt_sha256": hashlib.sha256(raw).hexdigest(), "streams": got}
    (ROOT / "data" / "memory-local.json").write_text(
        json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    globals()[sys.argv[1]](*sys.argv[2:])
