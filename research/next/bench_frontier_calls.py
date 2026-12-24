"""What public traces of frontier agents say about calls: cut answers, failures that follow failures, text read again.

37,000 calls to Claude, GPT, Gemini, Kimi and DeepSeek recorded by others (Exgentic, CDLA-Permissive-2.0).
Exploratory: no hypothesis was written before. Intervals: whole runs drawn again, 1,000 times (300 for all runs together).
"""

import itertools
import json
import random
from statistics import mean

from common import HERE, save

FAMILY = ("claude-opus-4-5", "gemini-3-pro", "gpt-5.2", "gpt-4.1", "Kimi-K2.5", "DeepSeek-V3.2")


def counts(calls):
    bad = [c[3] == 2 for c in calls]
    good = [c for c in calls if c[0]]
    again = sum(
        min(b[0], a[0] + (a[1] or 0)) for a, b in itertools.pairwise(good)
    )  # an upper bound: the start could have changed
    return {
        "calls": len(calls), "failed": sum(bad), "cut": sum(c[2] == "length" for c in calls),
        "after_failure": sum(bad[:-1]), "failed_after_failure": sum(a and b for a, b in itertools.pairwise(bad)),
        "after_success": sum(not a for a in bad[:-1]), "failed_after_success": sum(b and not a for a, b in itertools.pairwise(bad)),
        "read": sum(c[0] for c in good), "read_again": again, "written": sum(c[1] or 0 for c in good), "last": good[-1][0] if good else 0,
    }  # fmt: skip


def rates(rows):
    s = {k: sum(r[k] for r in rows) for k in rows[0]}
    share = lambda a, b: s[a] / s[b] if s[b] else None
    return {"failed": share("failed", "calls"), "failed_after_failure": share("failed_after_failure", "after_failure"),
            "failed_after_success": share("failed_after_success", "after_success"), "read_again": share("read_again", "read"), "tokens_read_per_token_written": share("read", "written")}  # fmt: skip


def main():
    rng, out = random.Random(4042026), {}
    runs = json.loads((HERE / "data/exgentic-calls.json").read_text("utf-8"))["runs"]
    for name in ("all", *FAMILY):
        rows = [
            counts(c) for _, _, model, c in runs if c and (name == "all" or name in (model or ""))
        ]
        if not rows:
            continue
        draws = [
            rates(rng.choices(rows, k=len(rows))) for _ in range(1000 if name != "all" else 300)
        ]
        point, cell = rates(rows), {"runs": len(rows), "calls": sum(r["calls"] for r in rows), "cut_answers": sum(r["cut"] for r in rows)}  # fmt: skip
        for k, v in point.items():
            seen = sorted(d[k] for d in draws if d[k] is not None)
            cell[k] = {"value": round(v, 4) if v is not None else None, "from": round(seen[int(0.025 * len(seen))], 4), "to": round(seen[int(0.975 * len(seen))], 4)} if seen else None  # fmt: skip
        cell["runs_with_a_failure"] = round(mean(r["failed"] > 0 for r in rows), 4)
        out[name] = cell
    save("s4_frontier_calls", {"data": "real", "origin": "calls recorded by third parties, analysis by AIS", "source": "Exgentic/agent-llm-traces, CDLA-Permissive-2.0", "models": out})  # fmt: skip


if __name__ == "__main__":
    main()
