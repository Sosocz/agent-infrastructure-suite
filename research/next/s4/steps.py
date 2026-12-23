"""L3: did the model write its additions, or announce a total? Reads the raw answers, keeps counts only.

python s4/steps.py granite gemma
"""

import json
import re
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def written(text):
    """At least one sum or running total before the final line."""
    before = re.split(r"total\s*:", text, flags=re.IGNORECASE)[0] if "\n" in text else text
    return bool(
        re.search(r"\d\s*\+|\+\s*\w*\s*\d|=\s*\d|→|subtotal|running", before, re.IGNORECASE)
    )


def main(model):
    db = sqlite3.connect(f"file:{(HERE / 'raw/answers.sqlite').as_posix()}?mode=ro", uri=True)
    out = {}
    for q, a in db.execute(
        "select request, answer from answers where experiment = 'split' and model = ?", [model]
    ):
        question, answer = json.loads(q)["messages"][-1]["content"], json.loads(a)
        if "What is the total price of" not in question:
            continue
        price = dict(re.findall(r"^(\w+): (\d+)$", question, re.MULTILINE))
        group = re.search(r"price of: (.*?)\? Add", question)[1].split(", ")
        said = re.findall(r"total\D{0,12}(\d+)", answer["text"], re.IGNORECASE)
        good = bool(said) and int(said[-1]) == sum(int(price[x]) for x in group)
        cell = out.setdefault(str(len(group)), {"steps written": [0, 0], "total announced": [0, 0]})
        way = cell["steps written" if written(answer["text"]) else "total announced"]
        way[0] += good
        way[1] += 1
    (HERE.parent / f"data/s4-steps-{model}.json").write_text(json.dumps(dict(sorted(out.items(), key=lambda x: int(x[0])))) + "\n", encoding="utf-8", newline="\n")  # fmt: skip
    print(model, out)


if __name__ == "__main__":
    for name in sys.argv[1:]:
        main(name)
