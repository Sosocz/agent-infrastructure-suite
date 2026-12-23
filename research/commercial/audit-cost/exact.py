"""Exact counts of stopped full permutations of binary labels for the registered audit designs."""
import json
from fractions import Fraction
from math import comb
from pathlib import Path

from backend.engines.audit import ppr_certifies


def law(n, bad, tolerance, look, cutoff, method):
    total = comb(n, bad)
    active = {0: 1}
    accepts = reads = ended = 0
    for draws in range(n + 1):
        next_active = {}
        for k, prefixes in active.items():
            if method == "ais":
                state = ppr_certifies(n, tolerance, Fraction(1, 20), draws, k)
            elif k > tolerance:
                state = "refuted"
            elif draws - k >= n - tolerance or (draws == look and k <= cutoff):
                state = "proved" if draws - k >= n - tolerance else "certified"
            else:
                state = "continue"
            if state != "continue":
                ways = prefixes * comb(n - draws, bad - k)
                ended += ways
                reads += draws * ways
                accepts += (state != "refuted") * ways
            else:
                if bad > k:
                    next_active[k+1] = next_active.get(k+1, 0) + prefixes
                if n-bad > draws-k:
                    next_active[k] = next_active.get(k, 0) + prefixes
        active = next_active
    assert ended == total
    if bad <= tolerance:
        assert accepts == total
    else:
        assert 20*accepts <= total
    return Fraction(reads,total), Fraction(accepts if bad > tolerance else 0,total)


def main():
    d = json.loads((Path(__file__).parent / "results.json").read_text(encoding="utf-8-sig"))
    result = []
    for n,bad in sorted({(r["n"],r["bad"]) for r in d["rows"]}):
        plan = d["designs"][str(n)]
        row = dict(n=n, bad=bad)
        arms = [law(n,bad,n//10,plan["look"],plan["cutoff"],m) for m in ("ais","classic")]
        for m,(reads,risk) in zip(("ais","classic"),arms,strict=True):
            row[m] = dict(expected_reads=str(reads), false_accept_probability=str(risk))
        excess = arms[0][0]-arms[1][0]
        reduction = arms[1][1]-arms[0][1]
        row["ais_extra_expected_reads"] = float(excess)
        row["false_accept_probability_reduction"] = float(reduction)
        row["risk_breakeven_in_reads"] = str(excess / reduction) if reduction else None
        result.append(row)
    print(json.dumps(result,indent=1))


if __name__ == "__main__":
    main()
