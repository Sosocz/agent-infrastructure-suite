"""G5 of s6/PROTOCOLE.md: the frozen engine on schemas nobody chose for it (JSONSchemaBench, MIT, test splits)."""

import json
import random
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor

from bench_portable import HERE, SEED, P, lint, value
from common import save

SPLIT = sys.argv[1] if len(sys.argv) > 1 else "test"
PARTS = ("Glaiveai2K", "Github_easy", "Github_medium")


def null_optional(schema, v):
    """The declared limit: somewhere in the value, an optional field is given and null."""
    if isinstance(v, list):
        return any(null_optional(schema, x) for x in v)
    return isinstance(v, dict) and any(x is None or null_optional(schema, x) for x in v.values())


def one(job):
    from jsonschema import Draft202012Validator as V

    n, text = job
    schema, rng, out = json.loads(text), random.Random(SEED + n), Counter(schemas=1)
    try:
        V.check_schema(schema)
    except Exception:  # noqa: BLE001 - anything here counts against the engine or the judge
        return out + Counter(not_a_valid_schema=1), None, None
    try:
        t = P.study({"name": str(n), "schema": schema})
    except Exception as e:  # noqa: BLE001 - a crash is a result
        return out + Counter(crashes=1), type(e).__name__, None
    if not t["portable"]:
        return out + Counter(refused=1), t["why"], None
    whole, first = P.original(schema), None
    old, new, read = V(schema), V(t["schema"]), V(whole)
    out["rewritten"] += 1
    again = P.inspect(t["schema"])
    out["refused_after_by_our_rules"] += any(again[p]["refused"] for p in again)
    out["refused_after_by_the_official_checker"] += bool(lint()(t["schema"]))
    left = t["as_is"]
    out["accepted_everywhere_as_is"] += not any(left[p]["refused"] for p in left)
    for _ in range(60):
        try:
            v = value(whole, rng)
            truth = old.is_valid(v)
        except Exception:  # noqa: BLE001 - anything here counts against the engine or the judge
            out["values_the_judge_cannot_read"] += 1
            continue
        try:
            sent = P.send(v, whole)
            said = new.is_valid(sent) and not P.errors(P.receive(sent, whole), whole)
        except (ValueError, TypeError, KeyError, AttributeError):
            said = False
        out["values"] += 1
        out["right_values"] += truth
        if said != truth:
            kind = "wrongly_accepted"
            if truth:
                kind = "lost_values"
                if not read.is_valid(v):
                    kind = "lost_by_a_declared_assumption"
                elif null_optional(whole, v):
                    kind = "declared_limit"
            out[kind] += 1
            if "declared" not in kind and first is None:
                first = [kind, n, whole, v]
    return out, None, first


def main():
    import duckdb

    out = {
        "data": "real",
        "source": f"JSONSchemaBench, revision 5bd0f464, {SPLIT} splits, MIT",
        "parts": {},
    }
    with ProcessPoolExecutor(6) as pool:
        for part in PARTS:
            table = duckdb.sql(
                f"select * from '{(HERE / 's6/raw' / part).as_posix()}{'' if SPLIT == 'test' else '-' + SPLIT}.parquet'"
            )
            rows = table.fetchall()
            at = table.columns.index("json_schema")
            total, why, bad = Counter(), Counter(), []
            for c, reason, first in pool.map(one, enumerate(r[at] for r in rows), chunksize=8):
                total += c
                why[reason] += reason is not None
                bad += [first] if first else []
            zero = dict.fromkeys(
                (
                    "crashes",
                    "wrongly_accepted",
                    "lost_values",
                    "refused_after_by_our_rules",
                    "refused_after_by_the_official_checker",
                ),
                0,
            )
            out["parts"][part] = (
                zero
                | dict(total)
                | {
                    "why_refused": dict(+why),
                    "schemas_with_a_disagreement": len(bad),
                }
            )
            for b in bad[:4]:
                print(part, json.dumps(b)[:700], file=sys.stderr)
    rows = out["parts"].values()
    glaive = out["parts"]["Glaiveai2K"]
    out["G5a"] = {"share": round(glaive["rewritten"] / glaive["schemas"], 4), "holds": glaive["rewritten"] >= 0.95 * glaive["schemas"]}  # fmt: skip
    wrong = sum(r.get(k, 0) for r in rows for k in ("lost_values", "wrongly_accepted", "crashes"))
    out["rewritten"], out["values"], out["schemas"] = (
        sum(r[k] for r in rows) for k in ("rewritten", "values", "schemas")
    )
    said = sum(
        r.get(k, 0) for r in rows for k in ("declared_limit", "lost_by_a_declared_assumption")
    )
    out["G5b"] = {"announced_differences": said, "wrong": wrong, "holds": wrong == 0}
    save("s6_portable_hidden" + ("" if SPLIT == "test" else "_" + SPLIT), out)


if __name__ == "__main__":
    main()
