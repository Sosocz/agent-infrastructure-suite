"""Compare, case by case and exactly, the R3 reference crossing risks with research/r3/r3_crossings.json.

The reference needs NumPy and SciPy (not in the project venv). Run it from a copy, isolated:
    python -I research/r3/compare_reference.py <path/to/copy/of/reference.py>
"""

import importlib.util
import json
import sys
from fractions import Fraction
from pathlib import Path


def main():
    spec = importlib.util.spec_from_file_location("r3_reference", sys.argv[1])
    ref = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ref)  # top level only defines functions; main() is not called
    mine = json.loads(Path(__file__).with_name("r3_crossings.json").read_text(encoding="utf-8"))
    mismatches = []
    for key, value in mine.items():
        n, k0, k = map(int, key.split(","))
        theirs = ref.finite_crossing(n, k, k0)
        if theirs != Fraction(value):
            mismatches.append((key, str(theirs), value))
    print(
        json.dumps({"cases": len(mine), "mismatches": len(mismatches), "examples": mismatches[:5]})
    )
    return 1 if mismatches else 0


if __name__ == "__main__":
    raise SystemExit(main())
