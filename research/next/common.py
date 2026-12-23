"""Shared by the benchmarks only. Engines stay single files without project imports."""

import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def engine(name):
    spec = importlib.util.spec_from_file_location(
        f"next_{name}", HERE / "bricks" / name / "engine.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def outcomes():
    return json.loads((HERE / "data" / "tau2-outcomes.json").read_text(encoding="utf-8"))["runs"]


def save(name, result):
    text = json.dumps(result, indent=1, sort_keys=True) + "\n"
    (HERE / "results" / f"{name}.json").write_text(text, encoding="utf-8", newline="\n")
    print(text)
