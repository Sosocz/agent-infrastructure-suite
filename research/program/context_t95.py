"""Does the needed evidence survive selection under a context budget?

Data: functions of the Python standard library installed here (PSF licence, read, not copied).
For one module, the context is every function without its docstring, and each question is the
first sentence of a docstring. The needed evidence is the function that docstring described.
Two conditions: function names visible, or replaced by `f` everywhere in their own source.

Protocol, fixed before the first run. Modules are split by hash: 40% to choose between variants
of our method, 60% for the reported figures. All methods fill the same budget the same way.
- H1: AIS keeps the evidence more often than head truncation, by 20 points at every budget.
- H2: AIS matches the MiniLM embedding baseline within 2 points, without any model.
- H3: fusing both (reciprocal rank, k=60) beats each alone. If so it is recommended when a model
  is already loaded. Intervals: 95% bootstrap over modules, differences paired.
This measures retention of evidence, not the answers of a language model.

Run: python -m research.program.context_t95 [output.json]
(needs torch, transformers and the cached all-MiniLM-L6-v2 weights, CPU only)
"""

import ast
import json
import os
import random
import re
import sys
import sysconfig
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from statistics import fmean
from time import perf_counter

os.environ.setdefault("HF_HUB_OFFLINE", "1")

# Loaded by path: the module is pure Python and the model environment has no HTTP client.
spec = spec_from_file_location(
    "context", Path(__file__).resolve().parents[2] / "sdk/python/ais_client/context.py"
)
context = module_from_spec(spec)
spec.loader.exec_module(context)

BUDGETS = (0.05, 0.1, 0.2)
MODULES, PER_MODULE = 70, 60


def functions(path):
    source = path.read_text(encoding="utf-8")
    lines = source.splitlines(keepends=True)
    found = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        doc = ast.get_docstring(node)
        body = lines[node.lineno - 1 : node.end_lineno]
        question = None
        if doc and isinstance(node.body[0], ast.Expr):
            a, b = node.body[0].lineno - node.lineno, node.body[0].end_lineno - node.lineno
            body = body[:a] + body[b + 1 :]
            question = re.split(r"(?<=[.!?])\s|\n\n", doc.strip())[0].replace("\n", " ")
        text = "".join(body)
        if len(body) >= 4 and len(text) <= 6000:
            ok = question and len(question.split()) >= 6
            found.append((node.name, text, question if ok else None))
    return found[:PER_MODULE]


def corpus():
    lib = Path(sysconfig.get_paths()["stdlib"])
    out = {}
    for path in sorted(lib.rglob("*.py")):
        name = path.relative_to(lib).as_posix()
        if re.search(r"site-packages|test|idlelib|lib2to3|pydoc_data|__pycache__", name):
            continue
        try:
            got = functions(path)
        except (SyntaxError, UnicodeDecodeError):
            continue
        if len(got) >= 20 and sum(q is not None for *_, q in got) >= 4:
            out[name] = got
    chosen = sorted(out, key=lambda n: sha256(n.encode()).hexdigest())[:MODULES]
    return {n: out[n] for n in chosen}


class MiniLM:
    def __init__(self):
        import torch
        from transformers import AutoModel, AutoTokenizer

        name = "sentence-transformers/all-MiniLM-L6-v2"
        self.torch = torch
        self.tokenizer = AutoTokenizer.from_pretrained(name)
        self.model = AutoModel.from_pretrained(name).eval()

    def __call__(self, texts):
        # Batches of similar length: same vectors, less padding.
        order, out = sorted(range(len(texts)), key=lambda i: len(texts[i])), []
        with self.torch.inference_mode():
            for i in range(0, len(texts), 32):
                batch = self.tokenizer(
                    [texts[j] for j in order[i : i + 32]],
                    padding=True,
                    truncation=True,
                    max_length=256,
                    return_tensors="pt",
                )
                hidden = self.model(**batch).last_hidden_state
                mask = batch["attention_mask"].unsqueeze(-1)
                mean = (hidden * mask).sum(1) / mask.sum(1)
                out.append(self.torch.nn.functional.normalize(mean, dim=1))
        return self.torch.cat(out)[self.torch.tensor(order).argsort()]


def ranked(values):
    return sorted(range(len(values)), key=lambda i: (-values[i], i))


def fused(a, b):
    points = [0.0] * len(a)
    for order in (ranked(a), ranked(b)):
        for place, i in enumerate(order):
            points[i] += 1 / (60 + place + 1)
    return points


def marginal(question, counts, sizes, budget):
    """Variant: concave coverage of the question per byte (budgeted submodular greedy)."""
    wanted = set(context.terms(question))
    have = [wanted & c.keys() for c in counts]
    weight = {t: 1 / (1 + sum(t in h for h in have)) for t in wanted}
    counts, left, order, used = dict.fromkeys(wanted, 0), set(range(len(sizes))), [], 0
    while True:
        best = max(
            (
                (sum(weight[t] * 0.5 ** counts[t] for t in have[i]) / sizes[i] ** 0.5, -i)
                for i in left
                if have[i] and used + sizes[i] <= budget
            ),
            default=None,
        )
        if best is None:
            return order
        i = -best[1]
        left.remove(i)
        order.append(i)
        used += sizes[i]
        for t in have[i]:
            counts[t] += 1


def evaluate(data, embed, masked):
    rows, seconds = [], {"ais_bm25": 0.0, "minilm": 0.0}
    for module, items in data.items():
        texts = [re.sub(rf"\b{re.escape(n)}\b", "f", t) if masked else t for n, t, _ in items]
        sizes = [len(t.encode()) for t in texts]
        asked = [(i, q) for i, (*_, q) in enumerate(items) if q]
        start = perf_counter()
        near = (embed([q for _, q in asked]) @ embed(texts).T).tolist()
        seconds["minilm"] += perf_counter() - start
        start = perf_counter()
        counts = context.index(texts)
        seconds["ais_bm25"] += perf_counter() - start
        for (gold, question), similar in zip(asked, near, strict=True):
            start = perf_counter()
            lexical = context.scores(question, counts)
            seconds["ais_bm25"] += perf_counter() - start
            shuffled = list(range(len(texts)))
            random.Random(f"{module}/{gold}").shuffle(shuffled)
            orders = {
                "head_truncation": list(range(len(texts))),
                "random": shuffled,
                "ais_bm25": ranked(lexical),
                "minilm": ranked(similar),
                "fusion": ranked(fused(lexical, similar)),
            }
            row = {"module": module}
            for share in BUDGETS:
                budget = int(share * sum(sizes))
                for name, order in orders.items():
                    row[name, share] = gold in context.fill(order, sizes, budget)[0]
                row["variant_coverage", share] = gold in marginal(question, counts, sizes, budget)
                row["fits", share] = sizes[gold] <= budget
            rows.append(row)
    return rows, seconds


def interval(rows, a, b=None):
    """Mean over questions, bootstrap over modules (questions of one module are dependent)."""
    groups = {}
    for r in rows:
        groups.setdefault(r["module"], []).append(r[a] - (r[b] if b else 0))
    groups, rng = list(groups.values()), random.Random(95)
    sums = [(sum(g), len(g)) for g in groups]
    draws = []
    for _ in range(2000):
        pick = rng.choices(sums, k=len(sums))
        draws.append(sum(s for s, _ in pick) / sum(n for _, n in pick))
    draws.sort()
    mean = fmean(x for g in groups for x in g)
    return [round(100 * v, 1) for v in (mean, draws[50], draws[1949])]


METHODS = (
    "head_truncation",
    "random",
    "ais_bm25",
    "variant_coverage",
    "minilm",
    "fusion",
    "fits",
)


def main():
    data = corpus()
    split = {n: int(sha256(b"split" + n.encode()).hexdigest(), 16) % 5 < 2 for n in data}
    out = {"lot": "T95", "python": sys.version.split()[0], "modules": len(data)}
    checks = []
    embed = MiniLM()
    for masked in (False, True):
        rows, seconds = evaluate(data, embed, masked)
        cost = {k: round(1000 * v / len(rows), 3) for k, v in seconds.items()}
        tune = [r for r in rows if split[r["module"]]]
        test = [r for r in rows if not split[r["module"]]]
        table = {
            str(s): {m: interval(test, (m, s)) for m in METHODS}
            | {
                f"ais_minus_{m}": interval(test, ("ais_bm25", s), (m, s))
                for m in ("head_truncation", "minilm", "variant_coverage")
            }
            | {
                f"fusion_minus_{m}": interval(test, ("fusion", s), (m, s))
                for m in ("ais_bm25", "minilm")
            }
            for s in BUDGETS
        }
        out["names_masked" if masked else "names_visible"] = {
            "questions": {"tune": len(tune), "test": len(test)},
            "tuning": {
                str(s): {m: interval(tune, (m, s)) for m in ("ais_bm25", "variant_coverage")}
                for s in BUDGETS
            },
            "evidence_kept_percent": table,
            "ms_per_question_cpu": cost,
        }
        checks += table.values()
    out["verdicts"] = {
        "H1_beats_truncation_by_20_points": all(
            c["ais_minus_head_truncation"][1] >= 20 for c in checks
        ),
        "H2_within_2_points_of_minilm": all(c["ais_minus_minilm"][1] >= -2 for c in checks),
        "H3_fusion_beats_both": all(
            c["fusion_minus_ais_bm25"][1] > 0 and c["fusion_minus_minilm"][1] > 0 for c in checks
        ),
    }
    return out


if __name__ == "__main__":
    text = json.dumps(main(), indent=1)
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(text + "\n", encoding="utf-8", newline="\n")
    print(text)
