"""Experiment 2 measurement. Usage: python -m research.commercial.exp2.measure WORKDIR [reviews.json]

WORKDIR holds tasks/, out/b0..b3/ and private/{truth,bounds}.json. V1 = full reference (const), V2 = bounds only.
Both go through the real T50 runner. Truth = independent comparison.
"""

import json
import sys
import tempfile
import time
from pathlib import Path

from integrations.verify import criteria
from research.commercial.exp1.measure import OBSERVER, clopper_upper


def plan_v1(task, answer):
    props = {
        "total_eur_cents": {"type": "integer", "const": answer["total_eur_cents"]},
        "kept_count": {"type": "integer", "const": answer["kept_count"]},
        "top_item": {"type": "string", "const": answer["top_item"]},
    }
    return {"revision": "r1", "items": [task], "critical": [task], "schema": shape(props)}


def plan_v2(task, bound):
    props = {
        "total_eur_cents": {"type": "integer", "minimum": 0, "maximum": bound["max_total"]},
        "kept_count": {"type": "integer", "minimum": 1, "maximum": bound["max_count"]},
        "top_item": {"type": "string", "enum": bound["items"]},
    }
    return {"revision": "r1", "items": [task], "critical": [task], "schema": shape(props)}


def shape(props):
    return {
        "type": "object",
        "required": sorted(props),
        "additionalProperties": False,
        "properties": props,
    }


def run(plan, task, src):
    spec = criteria.prepare(plan)
    data = criteria.digest(["ais.criteria.v1", "verify", OBSERVER, plan["items"], sorted(plan["critical"])])
    scope = {"observer": OBSERVER, "revision": "r1", "rule_version": spec["criterion_sha256"], "data_version": data}
    with tempfile.TemporaryDirectory() as snap:
        if src.is_file():
            (Path(snap) / (task + ".json")).write_bytes(src.read_bytes())
        event = criteria.evaluate(plan, {"id": "j" + task, "scope": scope}, Path(snap))
    return event["data"]["items"][0]["status"]


def main(work, reviews=None):
    work = Path(work)
    truth = json.loads((work / "private" / "truth.json").read_text())
    bounds = json.loads((work / "private" / "bounds.json").read_text())
    expected = {f"t{i:02}" for i in range(40)}
    if set(truth) != expected or set(bounds) != expected:
        raise ValueError("incomplete truth or bounds")
    if any(not (work / "out" / f"b{i // 10}" / f"t{i:02}.json").is_file() for i in range(40)):
        raise ValueError("producer capture incomplete")
    review = json.loads(Path(reviews).read_text(encoding="utf-8-sig")) if reviews else {}
    if reviews and (not isinstance(review, dict) or set(review) != expected
                    or any(v not in ("correct", "incorrect") for v in review.values())):
        raise ValueError("expected one correct/incorrect review per task")
    rows, started = [], time.perf_counter()
    for n, (tid, answer) in enumerate(sorted(truth.items())):
        src = work / "out" / f"b{n // 10}" / (tid + ".json")
        try:
            got = json.loads(src.read_text())
        except (OSError, ValueError):
            got = None
        ok = (
            isinstance(got, dict)
            and set(got) == set(answer)
            and all(got[k] == answer[k] and type(got[k]) is type(answer[k]) for k in answer)
        )
        rows.append(
            {
                "task": tid,
                "correct": ok,
                "v1": run(plan_v1(tid, answer), tid, src),
                "v2": run(plan_v2(tid, bounds[tid]), tid, src),
                "review": review.get(tid),
            }
        )
    seconds = time.perf_counter() - started
    wrong = [r for r in rows if not r["correct"]]
    report = {"tasks": len(rows), "truly_wrong": len(wrong), "verify_seconds_for_80_runs": round(seconds, 2)}
    detectors = {
        "V1_reference": lambda r: r["v1"] == "success",
        "V2_bounds_only": lambda r: r["v2"] == "success",
        "B_sonnet_review": lambda r: r["review"] == "correct",
    }
    for name, accepts in detectors.items():
        if name.startswith("B") and not review:
            continue
        fa = sum(accepts(r) for r in wrong)
        fr = sum(not accepts(r) for r in rows if r["correct"])
        report[name] = {
            "false_accepts": fa,
            "false_rejects": fr,
            "false_accept_rate_95_upper": round(clopper_upper(fa, len(wrong)), 4) if wrong else None,
        }
    report["V2_recall"] = round(1 - report["V2_bounds_only"]["false_accepts"] / len(wrong), 4) if wrong else None
    report["rows"] = rows
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:])
