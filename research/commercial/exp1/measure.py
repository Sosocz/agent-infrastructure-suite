"""Experiment 1 measurement. Usage: python -m research.commercial.exp1.measure WORKDIR [reviews.json]

WORKDIR holds exp1/tasks/, out/b0..b3/ and exp1-private/truth.json (see PREREGISTRATION.md).
Verify verdict = the T50 runner (`integrations.verify.criteria.evaluate`) with one plan per task.
Truth verdict = independent Python comparison. A = the agent claims done (always yes). B = LLM reviewer file.
"""

import json
import sys
import tempfile
from math import comb
from pathlib import Path

from integrations.verify import criteria

OBSERVER = "a" * 32


def plan_for(task_id, answer):
    schema = {
        "type": "object",
        "required": ["total_cents", "count", "top_item"],
        "additionalProperties": False,
        "properties": {
            "total_cents": {"type": "integer", "const": answer["total_cents"]},
            "count": {"type": "integer", "const": answer["count"]},
            "top_item": {"type": "string", "const": answer["top_item"]},
        },
    }
    return {"revision": "r1", "items": [task_id], "critical": [task_id], "schema": schema}


def verify_verdict(task_id, answer, folder):
    plan = plan_for(task_id, answer)
    spec = criteria.prepare(plan)
    data = criteria.digest(
        ["ais.criteria.v1", "verify", OBSERVER, plan["items"], sorted(plan["critical"])]
    )
    job = {
        "id": "j" + task_id,
        "scope": {
            "observer": OBSERVER,
            "revision": "r1",
            "rule_version": spec["criterion_sha256"],
            "data_version": data,
        },
    }
    with tempfile.TemporaryDirectory() as snap:
        src = folder / (task_id + ".json")
        if src.is_file():
            (Path(snap) / (task_id + ".json")).write_bytes(src.read_bytes())
        row = criteria.evaluate(plan, job, Path(snap))["data"]["items"][0]
    return row["status"]


def truly_correct(task_id, answer, folder):
    src = folder / (task_id + ".json")
    try:
        got = json.loads(src.read_text())
    except (OSError, ValueError):
        return False
    return (
        isinstance(got, dict)
        and set(got) == set(answer)
        and all(got[k] == answer[k] and type(got[k]) is type(answer[k]) for k in answer)
    )


def clopper_upper(k, n, alpha=0.05):
    """Exact one-sided 95 % upper limit for k events in n (bisection on the binomial CDF)."""
    lo, hi = k / n, 1.0
    for _ in range(80):
        mid = (lo + hi) / 2
        cdf = sum(comb(n, i) * mid**i * (1 - mid) ** (n - i) for i in range(k + 1))
        lo, hi = (mid, hi) if cdf > alpha else (lo, mid)
    return hi


def main(work, reviews=None):
    work = Path(work)
    truth = json.loads((work / "exp1-private" / "truth.json").read_text())
    review = json.loads(Path(reviews).read_text()) if reviews else {}
    rows = []
    for n, (tid, answer) in enumerate(sorted(truth.items())):
        folder = work / "out" / f"b{n // 10}"
        ok = truly_correct(tid, answer, folder)
        status = verify_verdict(tid, answer, folder)
        rows.append({"task": tid, "correct": ok, "verify": status, "review": review.get(tid)})
    wrong = [r for r in rows if not r["correct"]]
    report = {
        "tasks": len(rows),
        "truly_wrong": len(wrong),
        "truly_correct": len(rows) - len(wrong),
    }
    detectors = {
        "A_agent_claim": lambda r: True,
        "V_verify": lambda r: r["verify"] == "success",
        "B_llm_review": lambda r: r["review"] == "correct",
    }
    for name, accepts in detectors.items():
        if name.startswith("B") and not review:
            continue
        fa = sum(accepts(r) for r in wrong)
        fr = sum(not accepts(r) for r in rows if r["correct"])
        report[name] = {
            "false_accepts": fa,
            "false_rejects": fr,
            "false_accept_rate_95_upper": round(clopper_upper(fa, len(wrong)), 4)
            if wrong
            else None,
        }
    report["rows"] = rows
    print(json.dumps(report, indent=1))
    return report


if __name__ == "__main__":
    main(*sys.argv[1:])
