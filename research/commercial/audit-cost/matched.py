"""Compare the fixed-look reference under AIS's exact T+1 boundary risk."""
import json
from fractions import Fraction
from importlib import import_module
from pathlib import Path

experiments = import_module("research.commercial.audit-cost.run")
law = import_module("research.commercial.audit-cost.exact").law


def main():
    source = json.loads((Path(__file__).parent / "exact-result.json").read_text(encoding="utf-8-sig"))
    result = []
    for n in (100, 300):
        rows = [r for r in source if r["n"] == n]
        tolerance = n // 10
        boundary = next(r for r in rows if r["bad"] == tolerance+1)
        alpha = Fraction(boundary["ais"]["false_accept_probability"])
        look, cutoff = experiments.design(n, tolerance, [r["bad"] for r in rows], alpha)
        for r in rows:
            reads, risk = law(n,r["bad"],tolerance,look,cutoff,"classic")
            assert risk <= alpha
            result.append(dict(n=n,bad=r["bad"],look=look,cutoff=cutoff,
                               boundary_risk_target=str(alpha),classic_risk=str(risk),
                               classic_expected_reads=str(reads),
                               ais_extra_expected_reads=float(Fraction(r["ais"]["expected_reads"])-reads),
                               ais_minus_classic_risk=float(Fraction(r["ais"]["false_accept_probability"])-risk)))
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
