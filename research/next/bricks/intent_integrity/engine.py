"""Does the published figure still answer the question that was asked?

The question is fixed first: which records count (population), what a success is, what one unit is. The figure is
recomputed from a register the author of the figure does not control. If it differs, every simple change of definition
is tried, one at a time, and those that reproduce the figure are returned: a value dropped or kept alone, a filter
removed or replaced, one more status counted as a success, another unit, groups without any success left out.

Three verdicts: `kept`, `changed`, `undetermined` (records are missing and both remain possible). A figure given as a
rate only can agree by coincidence: the other definitions giving the same rate are listed in `also_explains`.
"""

import json
import sys
from fractions import Fraction


def matches(record, rule):
    return all(record.get(f) in allowed for f, allowed in rule.items())


def count(records, population, success, unit):
    """A unit is a success if one of its records is."""
    units = {}
    for i, r in enumerate(records):
        if matches(r, population):
            key = json.dumps(r.get(unit)) if unit else i
            units[key] = units.get(key, False) or matches(r, success)
    return sum(units.values()), len(units)


def variants(records, population, success, unit):
    """One change at a time. Fields with more than 12 values are identifiers: never filtered, but may define a unit."""
    fields = sorted({f for r in records for f in r})
    values = {f: sorted({r.get(f) for r in records}, key=repr) for f in fields}
    inside = [r for r in records if matches(r, population)]

    def told(change, field, value, rows, pop=population, win=success, one=unit):
        return {"change": change, "field": field, "value": value}, count(rows, pop, win, one)

    for f in fields:
        if f != unit:
            yield told("unit_is", f, None, inside, one=f)
        solved = {repr(r.get(f)) for r in inside if matches(r, success)}
        kept = [r for r in inside if repr(r.get(f)) in solved]
        yield told("drops_groups_without_success", f, None, kept)
        if f in population:
            wider = {g: v for g, v in population.items() if g != f}
            yield told("population_filter_removed", f, None, records, pop=wider)
            if len(values[f]) <= 12:
                for v in values[f]:
                    yield told("population_filter_replaced", f, v, records, pop=wider | {f: [v]})
        if len(values[f]) > 12 or f == unit:
            continue
        for v in values[f]:
            yield told("population_excludes", f, v, [r for r in inside if r.get(f) != v])
            yield told("population_only", f, v, [r for r in inside if r.get(f) == v])
            if f in success and v not in success[f]:
                yield told("success_includes", f, v, inside, win=success | {f: [*success[f], v]})
    if unit:
        yield told("unit_is_the_row", unit, None, inside, one=None)


def agrees(reported, k, n, digits):
    if "total" in reported and reported["total"] != n:
        return False
    if "successes" in reported and reported["successes"] != k:
        return False
    if "rate" in reported:
        return bool(n) and abs(Fraction(k, n) - Fraction(str(reported["rate"]))) <= Fraction(
            1, 2 * 10**digits
        )
    return True


def check(records, question, reported, missing=0, digits=3):
    if not reported or set(reported) - {"rate", "successes", "total"} or missing < 0:
        raise ValueError("invalid_request")
    population, success = question.get("population", {}), question["success"]
    unit = question.get("unit")
    k, n = count(records, population, success, unit)
    same = agrees(reported, k, n, digits)
    others = [
        what | {"successes": a, "total": b}
        for what, (a, b) in variants(records, population, success, unit)
        if (a, b) != (k, n) and agrees(reported, a, b, digits)
    ]
    if missing:
        # Any number of the missing records may belong to the population, each a success or not.
        possible = any(
            agrees(reported, k + s, n + m, digits) for m in range(missing + 1) for s in range(m + 1)
        )
        verdict = "undetermined" if possible else "changed"
    else:
        verdict = "kept" if same else "changed"
    return {
        "verdict": verdict,
        "recomputed": {"successes": k, "total": n, "rate": k / n if n else None},
        "bounds": [k / (n + missing), (k + missing) / (n + missing)] if n + missing else None,
        "also_explains" if verdict == "kept" else "explained_by": others[:20],
    }


def run(p):
    out = {"also_explains": [], "explained_by": []}
    return (
        out
        | check(p["records"], p["question"], p["reported"], p.get("missing", 0), p.get("digits", 3))
        | {
            "assumptions": [
                "the_register_is_written_independently_of_the_author_of_the_figure",
                "the_number_of_missing_records_is_known",
                "missing_records_are_new_units",
            ]
        }
    )


if __name__ == "__main__":
    json.dump(run(json.load(sys.stdin)), sys.stdout, sort_keys=True)
