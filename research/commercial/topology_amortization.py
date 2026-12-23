"""Secondary projections from T72 physical measurements. No solver rerun."""
import json
from fractions import Fraction
from pathlib import Path
from statistics import median


def project():
    path = Path(__file__).resolve().parents[1] / "finalization/c3/operations.json"
    cases = [r for r in json.loads(path.read_bytes()) if r["product"] == "topology"]
    if {r["trial"] for r in cases} != set(range(20)) or len(cases) != 20:
        raise ValueError("unexpected T72 trial population")
    rows = []
    for reuse in (1, 10, 100):
        for speed in (1, 10, 100):
            gains = []
            for r in cases:
                old, new = r["classic"], r["ais"]
                plan_gain = old["planning_ns"] - new["planning_ns"]
                execution_gain = old["execution_ns"] - new["execution_ns"]
                gains.append(plan_gain + Fraction(reuse * execution_gain, speed))
            rows.append(dict(reuse=reuse, speed=speed, pairs=len(gains), positive=sum(v>0 for v in gains),
                             median_gain_ms=float(median(gains)/10**6),
                             total_gain_ms=float(sum(gains)/10**6)))
    return rows


if __name__ == "__main__":
    print(json.dumps(project(), indent=1))
