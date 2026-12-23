"""What each engine costs to run: its own examples, through the same isolated host as the lab. python bench_costs.py

Measures depend on the computer. Memory is the peak of the child process, as Windows reports it.
"""

import json
import os
import subprocess
import sys
import time
from statistics import median

from common import HERE, save

RUNS = 5
# runs the engine as the host does, then reports its own peak memory
CHILD = """
import ctypes, runpy, sys
from ctypes import wintypes as w
if sys.argv[1] != "-": runpy.run_path(sys.argv[1], run_name="__main__")
class Memory(ctypes.Structure):
    _fields_ = [("cb", w.DWORD), ("faults", w.DWORD), ("peak", ctypes.c_size_t), ("rest", ctypes.c_size_t * 7)]
m = Memory(); m.cb = ctypes.sizeof(m)
k = ctypes.windll.kernel32; k.GetCurrentProcess.restype = w.HANDLE
k.K32GetProcessMemoryInfo(w.HANDLE(k.GetCurrentProcess()), ctypes.byref(m), m.cb)
print(m.peak, file=sys.stderr)
"""


def once(path, payload):
    start = time.perf_counter()
    p = subprocess.run(
        [sys.executable, "-c", CHILD, str(path)],
        input=json.dumps(payload), capture_output=True, text=True, check=False, timeout=60,
    )  # fmt: skip
    return (
        time.perf_counter() - start,
        int(p.stderr.split()[-1]) if p.returncode == 0 else 0,
        p.returncode,
    )


if __name__ == "__main__":
    out, idle = {}, median(once("-", {})[0] for _ in range(RUNS))
    for page in sorted((HERE / "bricks").glob("*/lab.json")):
        lab = json.loads(page.read_text(encoding="utf-8"))
        if not lab.get("examples"):
            continue
        rows = [
            [once(page.parent / "engine.py", x["payload"]) for _ in range(RUNS)]
            for x in lab["examples"]
        ]
        slow = max(rows, key=lambda r: median(x[0] for x in r))
        out[page.parent.name] = {
            "seconds": round(median(x[0] for x in slow), 3), "memory_mb": round(max(x[1] for r in rows for x in r) / 1e6, 1),
            "input_bytes": max(len(json.dumps(x["payload"])) for x in lab["examples"]),
            "lines_of_code": sum(bool(x.strip()) for x in (page.parent / "engine.py").read_text(encoding="utf-8").splitlines()),
            "failed_runs": sum(x[2] != 0 for r in rows for x in r),
        }  # fmt: skip
    save("s3_costs", {
        "data": "real", "computer": f"{os.cpu_count()} threads, 16 GB of memory, no graphics card used",
        "python_start_alone_seconds": round(idle, 3), "runs": RUNS, "engines": out,
    })  # fmt: skip
