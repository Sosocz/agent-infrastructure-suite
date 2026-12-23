"""Builds prediction tasks from real functions of this private repository: given the source and a call, what is returned?

The calls are those made by the tests. The answer is obtained by running the function alone. Never published code, so
no model has seen it. Usage: python s4/make_code_tasks.py
"""

import ast
import json
import math
import random
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
FOLDERS = [str(HERE / "bricks"), str(ROOT / "backend")]
seen = {}


def small(value, limit):
    try:
        text = repr(value)
        return text if len(text) <= limit and ast.literal_eval(text) == value else None
    except Exception:  # noqa: BLE001 any failure means: not a usable value
        return None


def short_floats(value):
    if isinstance(value, float):
        return math.isfinite(value) and value == round(value, 3)
    if isinstance(value, (list, tuple, set)):
        return all(map(short_floats, value))
    return (
        all(map(short_floats, [*value.keys(), *value.values()]))
        if isinstance(value, dict)
        else True
    )


def watch(frame, event, arg):
    code = frame.f_code
    if (
        event != "call"
        or code.co_name.startswith("<")
        or not code.co_filename.startswith(tuple(FOLDERS))
    ):
        return
    key = (code.co_filename, code.co_firstlineno, code.co_name)
    if len(seen.setdefault(key, set())) >= 40 or "self" in code.co_varnames[:1]:
        return
    names = code.co_varnames[: code.co_argcount + code.co_kwonlyargcount]
    if code.co_flags & 0x0C or not names:
        return
    values = [small(frame.f_locals.get(n), 160) for n in names]
    if all(values) and sum(map(len, values)) <= 260:
        seen[key].add(tuple(zip(names, values)))


tests = [str(HERE / f"test_{n}.py") for n in ("next", "s3", "settle")]
KEEP = [
    "math",
    "invariants",
    "pulse",
    "recheck",
    "canonical",
    "exchange_engine",
    "t75_concepts",
    "lifecycle",
    "preview_engine",
    "r15_audit",
]
tests += [str(ROOT / "tests" / f"test_{n}.py") for n in KEEP]
sys.setprofile(watch)
pytest.main(
    ["-q", "-x", "--maxfail=1000", "-p", "no:cacheprovider", "--basetemp", sys.argv[1], *tests]
)
sys.setprofile(None)

PER_FUNCTION, LINES = 8, 45


def bare(node):
    """Source without docstring: it may give the answer."""
    node = ast.parse(ast.unparse(node)).body[0]
    if isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant):
        node.body = node.body[1:]
    return ast.unparse(node) if node.body else ""


def alone(tree, name):
    """The function and what it needs from its own module, or None when that is too much."""
    functions = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    if name not in functions or functions[name].decorator_list:
        return None
    wanted, todo, used = [], [name], set()
    while todo:
        f = todo.pop()
        if f in wanted:
            continue
        wanted.append(f)
        names = {n.id for n in ast.walk(functions[f]) if isinstance(n, ast.Name)}
        used |= names
        todo += [n for n in names if n in functions]
    head = []
    for n in tree.body:
        if isinstance(n, (ast.Import, ast.ImportFrom)) and getattr(n, "module", "") != "__future__":
            n.names = [a for a in n.names if (a.asname or a.name).split(".")[0] in used]
            head += [ast.unparse(n)] if n.names else []
        elif isinstance(n, ast.Assign) and used & {
            t.id for t in n.targets if isinstance(t, ast.Name)
        }:
            head.append(ast.unparse(n))
    text = "\n".join([*head, *(bare(functions[f]) for f in reversed(wanted))])
    return text if 3 <= text.count("\n") + 1 <= LINES and len(text) < 2400 else None


def nudge(value, rng):
    """The same call with one or more numbers moved a little: a new question on the same real function."""
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, int):
        return max(0, value + rng.choice((-2, -1, 0, 1, 2, 3)))
    if isinstance(value, float):
        return (
            round(min(1, value * rng.choice((0.5, 1, 1, 1.5, 2))), 3)
            if 0 <= value <= 1
            else round(value, 2)
        )
    if isinstance(value, list):
        return [nudge(v, rng) for v in value]
    if isinstance(value, dict):
        return {k: nudge(v, rng) for k, v in value.items()}
    return value


tasks, rng = [], random.Random(4042026)
for (file, line, name), calls in sorted(seen.items()):
    code = alone(ast.parse(Path(file).read_text(encoding="utf-8")), name)
    if code is None:
        continue
    real = [(call, True) for call in rng.sample(sorted(calls), len(calls))]
    moved = [
        (tuple((k, repr(nudge(ast.literal_eval(v), rng))) for k, v in call), False)
        for call, _ in real * 6
    ]
    mine = []
    for call, original in real + moved:
        text = f"{name}({', '.join(f'{k}={v}' for k, v in call)})"
        try:
            space = {}
            exec(code, space)  # noqa: S102 our own functions, from this repository
            answer, twice = eval(text, space), eval(text, space)
        except Exception:  # noqa: BLE001, S112 a call that fails is not a task
            continue
        shown = small(answer, 60)
        if (
            shown is None
            or answer != twice
            or answer is None
            or not short_floats(answer)
            or isinstance(answer, (set, dict))
        ):
            continue
        if sum(t["answer"] == shown for t in mine) >= 2 or any(t["call"] == text for t in mine):
            continue
        mine.append(
            {
                "id": f"{Path(file).parent.name}.{name}.{len(mine)}",
                "function": name,
                "code": code,
                "call": text,
                "answer": shown,
                "call_from_a_test": original,
            }
        )
        if len(mine) == PER_FUNCTION:
            break
    if len({t["answer"] for t in mine}) > 1:  # always the same answer: nothing to predict
        tasks += mine
rng.shuffle(tasks)
Path(HERE / "data" / "code-tasks.json").write_text(
    json.dumps(tasks, indent=0) + "\n", encoding="utf-8", newline="\n"
)
print(
    len(seen),
    "functions seen,",
    len(tasks),
    "tasks from",
    len({t["function"] for t in tasks}),
    "functions,",
    sum(t["call_from_a_test"] for t in tasks),
    "calls from tests",
)
