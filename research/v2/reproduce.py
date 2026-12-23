"""Reproduce the two reviewed programs in isolation. Never write into reference/."""

import json
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent


def reproduce():
    rows = {}
    for family, expected_name, produced in (
        ("r4", "r4_results_previous.json", "results.json"),
        ("r5", "r5_results.json", "r5_results.json"),
    ):
        src = ROOT / "reference" / f"{family}_reference.py"
        with TemporaryDirectory(prefix="ais-reference-") as tmp:
            copy = Path(tmp) / src.name
            copy.write_bytes(src.read_bytes())
            subprocess.run(
                [sys.executable, "-I", "-B", str(copy)],
                cwd=tmp,
                check=True,
                timeout=60,
                capture_output=True,
            )
            result = json.loads((Path(tmp) / produced).read_text(encoding="utf-8"))
        if result != json.loads((src.parent / expected_name).read_text(encoding="utf-8")):
            raise RuntimeError(f"{family} reproduction differs from supplied results")
        rows[family] = {
            "program_sha256": sha256(src.read_bytes()).hexdigest(),
            "equal_json": True,
            "result": result,
        }
    return rows


if __name__ == "__main__":
    print(json.dumps(reproduce(), indent=2))
