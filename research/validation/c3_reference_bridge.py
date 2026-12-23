"""Check the frozen external reference against the shipped implementations, no DB."""

import hashlib
import sys
import zipfile
from pathlib import Path

from backend.engines.topology import fixed_risk
from integrations.transfer.evidence import select


def run(path):
    raw = Path(path).read_bytes()
    if (
        hashlib.sha256(raw).hexdigest()
        != "c68455d7892e801b0fe5131f52f872c1d4fd416637dbff0339731a900c1e4cb8"
    ):
        raise ValueError("unreviewed archive")
    from io import BytesIO

    with zipfile.ZipFile(BytesIO(raw)) as z:
        code = z.read("ais_c3_rd_reference.py")
    ns = {"__name__": "reviewed_c3"}
    exec(compile(code, "ais_c3_rd_reference.py", "exec"), ns)  # noqa: S102
    milp, cut = ns["exact_context"], ns["risk_cut"]

    def compare_context(costs, weights, alternatives, budget):
        expected, ids = milp(costs, weights, alternatives, budget)

        def keyed(seq):
            return {str(i): v for i, v in enumerate(seq)}

        actual = select(
            keyed(costs),
            keyed(weights),
            keyed([[set(map(str, a)) for a in aa] for aa in alternatives]),
            [],
            budget,
        )
        assert (actual["weight"], -actual["bytes"]) == expected
        return expected, ids

    def compare_risk(graph, s, t, risks):
        expected = cut(graph, s, t, risks)
        actual = fixed_risk(
            {str(k): list(map(str, graph.predecessors(k))) for k in graph},
            [str(s)],
            [str(t)],
            {str(k): r for k, r in risks.items()},
        )
        assert actual["worst_open_path_ppm"] == round(expected * 1000000)
        return expected

    ns.update(exact_context=compare_context, risk_cut=compare_risk)
    ns["run"]()


if __name__ == "__main__":
    run(sys.argv[1])
