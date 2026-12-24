"""Shared by every collection: answers kept, invalid runs stopped at once, interrupted runs resumed.

- `Harness.ask` keeps each answer in a local SQLite file, under the hash of the model and of the whole request. Asking
  again returns the same answer without the model: a stopped collection, even a sequential one, replays then goes on.
- `Harness.note` counts cut and unreadable answers by arm. Past the number allowed for the planned size, the arm is void
  for certain and the whole experiment stops there.
- `Harness.qualify` runs the small sample and asks `preflight`. No receipt, no collection.
Any server with the common "chat completions" format will do.
"""

import hashlib
import json
import sqlite3
import time
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from threading import Lock

from common import HERE, engine

P = engine("preflight")


class Invalid(Exception):
    """The experiment cannot be used any more, whatever comes next."""


class Harness:
    def __init__(
        self,
        model,
        name,
        url="http://127.0.0.1:8091/v1/chat/completions",
        slots=8,
        folder=HERE / "s4" / "raw",
        send=None,
    ):
        folder.mkdir(parents=True, exist_ok=True)
        self.model, self.name, self.url, self.slots = model, name, url, slots
        self.lock, self.send = Lock(), send or self.post
        self.db = sqlite3.connect(
            folder / "answers.sqlite", check_same_thread=False, isolation_level=None
        )
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS answers (key TEXT PRIMARY KEY, model TEXT, experiment TEXT, request TEXT, answer TEXT, at REAL)"
        )
        self.asked, self.reused, self.tokens = 0, 0, 0
        self.planned, self.max_invalid, self.void = {}, 0.02, None
        self.bad, self.seen = Counter(), Counter()

    def close(self):
        self.db.close()

    def post(self, body):
        call = urllib.request.Request(
            self.url, json.dumps(body).encode(), {"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(call, timeout=900) as r:
            return json.load(r)

    def ask(self, text, limit=400, temperature=0.0, seed=0, before=(), again=0):
        """again: any number above 0 asks the same thing anew, to measure the noise of the server."""
        if self.void:
            raise Invalid(self.void)
        body = {"messages": [*before, {"role": "user", "content": text}], "max_tokens": limit, "temperature": temperature,
                "seed": seed, "chat_template_kwargs": {"enable_thinking": False}}  # fmt: skip
        key = hashlib.sha256(
            json.dumps([self.model, body, again], sort_keys=True).encode()
        ).hexdigest()
        with self.lock:
            row = self.db.execute("SELECT answer FROM answers WHERE key = ?", (key,)).fetchone()
        if row:
            out = json.loads(row[0])
        else:
            got = self.send(body)
            choice, usage = got["choices"][0], got["usage"]
            out = {"text": choice["message"]["content"] or "", "in": usage["prompt_tokens"], "out": usage["completion_tokens"], "cut": choice["finish_reason"] == "length"}  # fmt: skip
            with self.lock:
                self.db.execute("INSERT OR IGNORE INTO answers VALUES (?,?,?,?,?,?)", (key, self.model, self.name, json.dumps(body), json.dumps(out), time.time()))  # fmt: skip
        with self.lock:
            self.asked, self.reused = self.asked + 1, self.reused + bool(row)
            self.tokens += out["in"] + out["out"]
        return out

    def note(self, arm, invalid):
        """To call for every answer that counts. Stops everything once the arm is void for certain.

        During the sample, stops as soon as so many invalid answers would be a one in a thousand accident.
        Never before ten answers: the first tasks of a series are not like the others.
        """
        with self.lock:
            self.seen[arm] += 1
            self.bad[arm] += bool(invalid)
            if not self.planned:
                if invalid and not self.void and self.seen[arm] >= 10 and P.tail(self.bad[arm], self.seen[arm], self.max_invalid) <= 0.001:  # fmt: skip
                    self.void = f"{arm}: {self.bad[arm]} invalid answers in the first {self.seen[arm]} of the sample"
            elif arm not in self.planned:
                return
            elif self.bad[arm] > P.allowed(self.planned[arm], self.max_invalid) and not self.void:
                self.void = f"{arm}: {self.bad[arm]} invalid answers, {self.max_invalid:.0%} of {self.planned[arm]} allowed"
        if self.void:
            raise Invalid(self.void)

    def each(self, function, jobs):
        with ThreadPoolExecutor(self.slots) as pool:
            return list(pool.map(function, jobs))

    def noise(self, texts, **options):
        """The same questions asked twice for real."""
        got = self.each(lambda t: [self.ask(t, again=k, **options)["text"] for k in (0, 1)], texts)
        return {"asked": len(got), "same": sum(a == b for a, b in got)}

    def qualify(self, payload):
        """Writes the receipt and refuses to go on without a go."""
        receipt = P.run(payload) | {
            "model": self.model,
            "experiment": self.name,
            "tokens_spent": self.tokens,
        }
        path = HERE / "data" / f"preflight-{self.name}-{self.model}.json"
        path.write_text(json.dumps(receipt, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(
            self.model, self.name, "preflight:", receipt["verdict"], receipt["blocking"], flush=True
        )
        if receipt["verdict"] != "go":
            raise Invalid(f"preflight says {receipt['verdict']}: {', '.join(receipt['blocking'])}")
        self.bad.clear()  # the sample was judged, the collection starts from zero
        self.planned = dict.fromkeys(payload["arms"], payload["planned"])
        self.max_invalid = payload.get("max_invalid", 0.02)
        return receipt
