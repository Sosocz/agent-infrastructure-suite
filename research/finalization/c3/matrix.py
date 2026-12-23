"""Cross-index source definitions and successful XML cases. No inferred coverage."""

import ast
import json
import re
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from functools import cache
from hashlib import sha256
from pathlib import Path

here = Path(__file__).parent
base = here.parent
M = base / "CAPABILITY-MATRIX.json"
rows = json.loads(M.read_text("utf8"))
assert [r["id"] for r in rows] == list(range(1, 32))
tests = defaultdict(set)
reports = defaultdict(set)
for report in ["regression", "scope", "cross", "git", "certificates"]:
    for case in ET.parse(here / (report + ".xml")).iter("testcase"):
        assert not any(case.find(name) is not None for name in ("error", "failure", "skipped"))
        path = case.get("classname").replace(".", "/") + ".py"
        tests[path].add(case.get("name"))
        reports[path].add("c3/" + report + ".xml")


@cache
def definitions(path):
    return {
        n.name: n.lineno
        for n in ast.walk(ast.parse(Path(path).read_text("utf-8-sig")))
        if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
    }


def extend(i, symbols, checks, remain):
    item = rows[i - 1]
    for sym in symbols.split():
        if sym not in item["code"]:
            item["code"] += "; " + sym
        item["symboles"][sym] = True
    for test in checks.split():
        if test not in item["validation"]:
            item["validation"] += "; " + test
    item["reste"] = remain


extend(
    5,
    "integrations/transfer/resume.py::run_index integrations/transfer/resume.py::resume integrations/transfer/resume.py::resume_index",
    "tests/api/test_transfer_resume.py research/finalization/c3/test_runner.py",
    "Étendre seulement aux exécutants dont les lectures peuvent être attestées. Mesurer des missions indépendantes.",
)
rows[4].update(
    limitation="Reprise automatique validée pour le seul indexeur texte fermé sur snapshot immuable. Sans source de couverture fiable, abstention. Un tiers peut mentir sur une trace.",
    maturite="intégration locale fermée, revue technique C1",
)
extend(
    9,
    "integrations/verify/cooperative.py::Connector backend/modules/runtime.py::reconcile",
    "tests/api/test_t72_provider.py tests/independent/test_t72_c2_verify.py",
    "Valider les registres et la réconciliation chez un fournisseur autorisé.",
)
extend(
    10,
    "",
    "research/finalization/c3/operations.py",
    "Recalibrer les durées sous contention. Tous les délais ultra-courts du pilote sont dépassés.",
)
extend(
    11,
    "",
    "research/finalization/c3/operations.py",
    "Faire annoter les causes communes sur dossiers externes indépendants.",
)
extend(
    13,
    "integrations/transfer/resume.py::resume",
    "tests/api/test_transfer_resume.py",
    "Tester un budget fixe sur des missions terrain. Égalité des tokens locaux sur 12 paires.",
)
extend(
    15,
    "",
    "tests/api/test_t72_provider.py",
    "Déterminer les bornes d’horloge et de rétention avec le fournisseur.",
)
extend(
    17,
    "",
    "tests/independent/test_t72_c2_sampling.py tests/independent/test_t72_c2_campaign.py",
    "Calibrer les verdicts et garantir une identité stable de lot.",
)
extend(
    18,
    "",
    "tests/api/test_agent_team_continuity.py",
    "Mesurer le coût humain des collisions sur missions réelles.",
)
extend(
    21,
    "",
    "tests/api/test_transfer_resume.py",
    "Étendre la provenance à des lecteurs contrôlés indépendamment.",
)
extend(
    26,
    "integrations/remote.py::tenant_gateway",
    "tests/independent/test_t72_c2_oauth.py",
    "Relier les comptes réels à un IdP administré après autorisation.",
)
extend(
    29,
    "",
    "tests/independent/test_t72_c2_certificates.py",
    "Compléter la revue de provenance des autorités et de la validité courante.",
)
extend(
    30,
    "integrations/agent_team/team.py::_checkpoint integrations/agent_team/team.py::reserve",
    "tests/api/test_agent_team_continuity.py tests/api/test_release_fence.py tests/independent/test_rotation_order.py",
    "Mesurer la saturation sur hôte stable et la compréhension réelle des messages.",
)
rows[29]["maturite"] = "client et PostgreSQL testés sur base isolée, verrou coopératif"
rows[30]["maturite"] = "simulation locale historique, Supervisor réel en pause"
for row in rows:
    refs = {}
    for sym in row["symboles"]:
        path, name = sym.split("::")
        line = definitions(path).get(name)
        refs[sym] = line
        if not line:
            print("unresolved", sym)
        row["symboles"][sym] = bool(line)
    row["lignes_sources"] = refs
    paths = set(re.findall(r"(?:tests|research)/[\w/.-]+\.py", row["validation"]))
    row["preuves_c3"] = {
        p: {"cas_distincts_du_fichier": len(tests[p]), "rapports": sorted(reports[p])}
        for p in sorted(paths)
        if tests[p]
    }
    row["empreintes_sources"] = {
        path: sha256(Path(path).read_bytes()).hexdigest()
        for path in sorted({s.split("::")[0] for s in refs})
    }
    row["portee_preuves"] = (
        "Tests par fichier, sans inférence de couverture. tests_executés_par_fichier renvoie à validated.xml historique."
    )
    if row["id"] in [1, 5, 10, 11, 13, 17, 18, 24, 30]:
        row["mesure_c3"] = {
            5: "c3/paired.jsonl",
            13: "c3/paired.jsonl",
            18: "c3/races.jsonl",
            30: "c3/races.jsonl",
        }.get(row["id"], "c3/operations.json")
print(
    len(rows),
    "rows",
    sum(len(r["symboles"]) for r in rows),
    "symbols",
    sum(map(len, tests.values())),
    "unique file/case pairs",
)
result = json.dumps(rows, ensure_ascii=False, indent=2) + "\n"
if "--write" in sys.argv:
    M.write_text(result, "utf8", newline="\n")
else:
    print("matrix up to date", result == M.read_text("utf8"))
