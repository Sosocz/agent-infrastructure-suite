"""Matrix of the 22 concepts and 31 capabilities after T92-T97, with a 0 to 8 maturity level.

The T88 matrix is the starting point and stays unchanged. A level describes the scope proven by the
evidence of the row, not the whole ambition of the concept. Rules checked by tests/test_t97_matrix.py:
level 4 needs a test, level 5 a saved result, and no row goes above 5, since no external mission,
independent security review or long load test exists.

Run: python -m scripts.t97_matrix
"""

import json
from graphlib import TopologicalSorter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = "research/program/results/"
LEVELS = {
    0: "absent",
    1: "spécification",
    2: "prototype",
    3: "implémentation complète",
    4: "intégration à AIS",
    5: "validation expérimentale reproductible",
    6: "qualification sécurité, performance et résilience",
    7: "missions externes représentatives",
    8: "aptitude commerciale",
}
LINKS = {  # concept: (capabilities, products)
    "01": ([9, 15, 20], ["Verify"]),
    "02": ([8, 12, 21], ["Audit"]),
    "03": ([8, 27], ["Audit"]),
    "04": ([15, 26], ["Audit", "Sync"]),
    "05": ([8, 12, 16, 21], ["Audit"]),
    "06": ([1, 17, 25], ["Audit", "Topology"]),
    "07": ([6, 8, 16, 29], ["Transfer", "Audit"]),
    "08": ([17, 25], ["Audit", "Sync"]),
    "09": ([17, 24], ["Audit"]),
    "10": ([13, 14], ["Transfer"]),
    "11": ([14, 28], ["Verify"]),
    "12": ([6, 29], ["Transfer"]),
    "13": ([24, 30], ["Sync"]),
    "14": ([18, 24, 30], ["Sync"]),
    "15": ([8, 14], ["Transfer"]),
    "16": ([18, 25, 26], ["Sync"]),
    "17": ([15, 18, 26], ["Sync"]),
    "18": ([21, 24], ["Sync"]),
    "19": ([7, 23], ["Verify", "Audit"]),
    "20": ([22, 24, 30], ["Sync"]),
    "21": ([17, 26, 27, 29], ["Audit"]),
    "22": ([13], ["Transfer"]),
}
DEPENDS = {  # concept: concepts whose engine it imports or whose stored records it reads
    "03": ["02"],
    "04": ["16"],
    "05": ["02", "03"],
    "07": ["03"],
    "08": ["06"],
    "12": ["03", "15"],
    "15": ["03"],
    "17": ["16"],
}
C5 = {  # concept: saved result supporting level 5
    "03": "t86-signal-v2-perf.json",
    "05": "conclusion-web-t92.json",
    "07": "federation-t94.json",
    "10": "context-t95.json",
    "11": "computation-t88.json",
    "12": "privacy-t97.json",
    "15": "replicas-t96.json",
    "16": "t82-flow-v2-perf.json",
    "21": "autonomy-t93.json",
}
K5 = {
    10: "topology-local-t90.json",
    11: "independence-local-t91.json",
    17: "privacy-t97.json",
    19: "pulse-prediction-t86.json",
    24: "allocation-t85.json",
    25: "psychometrics-t87.json",
    28: "t86-collective.json",
}
NEW = {
    "concepts": {
        "06": {
            "preuves": [
                "tests/api/test_observation_api.py",
                "tests/independent/test_observation.py",
            ]
        },
        "05": {
            "ajouté": "Graphe durable de conclusions, propagation incrémentale, avis signés, historique, agenda de vérification.",
            "mesure": "Verdicts égaux au recalcul complet à chaque correction. 1 200 conclusions : 39 ms en HTTP contre 35 ms pour tout relire en base. Aucun gain de temps établi à cette taille (H3 fausse).",
            "limite": "Une organisation par graphe. La véracité des sources reste déclarée. Un cycle entre conclusions est refusé.",
            "reste": "Mesurer au-delà de 10 000 conclusions et sur des révisions réelles.",
            "preuves": [
                "tests/api/test_conclusion_web_api.py",
                "tests/independent/test_conclusion_web.py",
            ],
        },
        "07": {
            "ajouté": "Journaux signés par émetteur, confiance par espace de noms, détection de journaux contradictoires, rotation de clé, synchronisation entre installations.",
            "mesure": "1 000 faits à deux sauts en 0,81 s. Émetteur menteur détecté par les trois nœuds. Usage arrêté 4,05 s après un silence, limite fixée à 4 s.",
            "limite": "Trois processus sur une machine. Un émetteur qui ment de façon constante n’est pas détecté. Pas de découverte automatique des émetteurs.",
            "reste": "Piloter entre deux organisations réelles sur deux réseaux.",
            "preuves": [
                "tests/api/test_federation_api.py",
                "tests/independent/test_federation.py",
            ],
        },
        "10": {
            "ajouté": "Sélection de passages sous budget, passages obligatoires, empreintes, score externe facultatif.",
            "mesure": "À 10 % du volume, le passage utile est conservé dans 68 % des cas avec BM25, 79 % avec MiniLM, 17 % par simple troncature. H2 et H3 fausses.",
            "limite": "Questions construites sur la bibliothèque standard Python. La qualité des réponses d’un grand modèle n’est pas mesurée.",
            "reste": "Mesurer le succès des missions et le coût total avec un modèle réel.",
            "preuves": ["tests/api/test_t94_clients.py", "tests/independent/test_computation.py"],
        },
        "12": {
            "ajouté": "Statistiques bruitées par gaussienne discrète exacte, budget zCDP durable, rejeu sans surcoût.",
            "mesure": "Attaquant le plus informé : 57 à 60 % de réussite avec budget (borne 61 %), 100 % après 200 réponses sans registre. Erreur moyenne d’un comptage à rho 0,1 : 1,7.",
            "limite": "L’hôte voit les totaux exacts. La sensibilité est déclarée. Aucun calcul multipartite.",
            "reste": "Étudier l’agrégation sans hôte de confiance.",
            "preuves": ["tests/api/test_privacy_api.py", "tests/independent/test_privacy.py"],
        },
        "15": {
            "ajouté": "Lecture par empreinte depuis plusieurs copies non fiables, bascule et requête de secours.",
            "mesure": "800 lectures avec pannes injectées : aucun contenu altéré accepté contre 41 sans contrôle, p99 de 41 ms contre 251 ms, 1,15 requête par lecture.",
            "limite": "Pannes simulées sur une machine. Aucun déploiement régional.",
            "reste": "Mesurer entre régions réelles.",
            "preuves": ["tests/test_replicas.py", "tests/api/test_t82_cache.py"],
        },
        "21": {
            "ajouté": "Niveaux gagnés par preuves séquentielles, permis à usage unique, audit aléatoire, rétrogradation, expiration.",
            "mesure": "Agent exactement au seuil de risque : 4 % de promotions injustifiées, contre 33 % (postérieur à 95 %) et 100 % (30 succès de suite). Agent sûr : coût 2 467 contre 4 000 sous supervision totale.",
            "limite": "Simulation. Sous dérive, la règle des 30 succès coûte moins (3 450 contre 4 650). Le système qui agit doit exiger le permis.",
            "reste": "Piloter avec un exécuteur réel et des résultats observés.",
            "preuves": ["tests/api/test_autonomy_api.py", "tests/independent/test_autonomy.py"],
        },
    },
    "capacités": {
        4: {
            "ajouté": "Intervalles exacts, à taille fixe et valides à tout moment, à côté de Wilson.",
            "preuves": ["tests/api/test_r1_routes.py", "tests/test_pulse_anytime.py"],
        },
        8: {
            "ajouté": "Expiration propagée aux conclusions dépendantes.",
            "preuves": ["tests/api/test_conclusion_web_api.py"],
        },
        13: {
            "ajouté": "Sélection de contexte mesurée sous budget.",
            "preuves": ["tests/api/test_t94_clients.py"],
        },
        16: {
            "ajouté": "Désaccord entre énoncés d’une conclusion et entre émetteurs signalé, sans arbitrage.",
            "limite": "Porte sur des énoncés identifiés par empreinte. Les contradictions de sens restent invisibles.",
            "preuves": ["tests/api/test_conclusion_web_api.py", "tests/api/test_federation_api.py"],
        },
        23: {
            "état": "partiel",
            "ajouté": "Routes, OpenAPI, SDK et MCP pour l’effet causal sur modèle déclaré et pour les bornes causales.",
            "limite": "Le graphe causal et les hypothèses sont fournis. Aucune découverte causale.",
            "reste": "Comparer à une intervention réelle.",
            "preuves": [
                "tests/api/test_counterfactual_api.py",
                "tests/independent/test_counterfactual.py",
            ],
        },
        26: {
            "ajouté": "Permis d’action à usage unique lié à l’empreinte, avec second approbateur.",
            "preuves": ["tests/api/test_autonomy_api.py"],
        },
        29: {
            "ajouté": "Confiance explicite par émetteur et espace de noms, preuve de journal contradictoire.",
            "preuves": ["tests/api/test_federation_api.py"],
        },
    },
}


def merge(row, patch, level, result):
    out = {
        "id": row["id"],
        "nom": row["nom"],
        "avant": row["état"],
        "état": patch.get("état", row["état"]),
        "niveau": level,
        "ajouté": patch.get("ajouté", ""),
        "mesure": patch.get("mesure", ""),
        "limite": patch.get("limite", row.get("limite") or ""),
        "reste": patch.get("reste", row["reste"]),
        "preuves": list(dict.fromkeys([*patch.get("preuves", []), *row["preuves"]])),
    }
    if result:
        out["preuves"].insert(0, RESULTS + result)
    return out


def build():
    old = json.loads((ROOT / "research/program/matrix-t88.json").read_text(encoding="utf-8"))
    concepts = []
    for row in old["concepts"]:
        n = row["id"]
        level = 2 if n == "22" else 5 if n in C5 else 4
        item = merge(row, NEW["concepts"].get(n, {}), level, C5.get(n))
        capabilities, products = LINKS[n]
        concepts.append(
            item
            | {"capacités": capabilities, "produits": products, "dépend_de": DEPENDS.get(n, [])}
        )
    capabilities = []
    for row in old["capacités"]:
        n = row["id"]
        item = merge(row, NEW["capacités"].get(n, {}), 5 if n in K5 else 4, K5.get(n))
        capabilities.append(item | {"concepts": [c for c, v in LINKS.items() if n in v[0]]})
    order = list(TopologicalSorter({c: DEPENDS.get(c, []) for c in LINKS}).static_order())
    return {
        "lot": "T97",
        "base": "research/program/matrix-t88.json",
        "échelle": {str(k): v for k, v in LEVELS.items()},
        "ordre_des_dépendances": order,
        "concepts": concepts,
        "capacités": capabilities,
    }


def page(data):
    def link(path):
        return f"[{Path(path).name}](../{path})"

    counts = {k: [r["niveau"] for r in data[k]] for k in ("concepts", "capacités")}
    lines = [
        "# Matrice T97 : 22 concepts et 31 capacités",
        "",
        (
            "Page produite par `python -m scripts.t97_matrix`. La [matrice T88](MASTER-MATRIX.md) reste "
            "l’état précédent. Le niveau décrit le périmètre prouvé par la ligne, pas l’ambition complète "
            "du concept."
        ),
        "",
        "Échelle : " + ", ".join(f"{k} {v}" for k, v in data["échelle"].items()) + ".",
        "",
        (
            "Aucune ligne ne dépasse 5. Il manque une revue de sécurité indépendante, une charge "
            "prolongée et des missions externes."
        ),
        "",
    ]
    for key, title in (("concepts", "Concepts"), ("capacités", "Capacités")):
        tally = ", ".join(
            f"{counts[key].count(n)} au niveau {n}" for n in sorted(set(counts[key]), reverse=True)
        )
        lines += [
            f"## {title}",
            "",
            tally + ".",
            "",
            "| Élément | Niveau | État avant → après | Preuves | Travail restant |",
            "|---|---|---|---|---|",
        ]
        for r in data[key]:
            proofs = ", ".join(link(p) for p in r["preuves"][:3])
            lines.append(
                f"| {r['id']} {r['nom']} | {r['niveau']} | {r['avant']} → {r['état']} "
                f"| {proofs} | {r['reste']} |"
            )
        lines.append("")
    lines += ["## Ajouts et mesures de T92 à T97", ""]
    for key in ("concepts", "capacités"):
        for r in data[key]:
            if r["ajouté"]:
                lines += [f"**{r['id']} {r['nom']}.** {r['ajouté']}"]
                if r["mesure"]:
                    lines += ["", f"Mesure : {r['mesure']}"]
                lines += ["", f"Limite : {r['limite']}", ""]
    lines += [
        "## Correspondance",
        "",
        "| Concept | Capacités | Produits | Dépend de |",
        "|---|---|---|---|",
    ]
    names = {r["id"]: r["nom"] for r in data["capacités"]}
    for r in data["concepts"]:
        caps = ", ".join(f"{n} {names[n]}" for n in r["capacités"])
        lines.append(
            f"| {r['id']} {r['nom']} | {caps} | {', '.join(r['produits'])} "
            f"| {', '.join(r['dépend_de']) or 'aucun'} |"
        )
    lines += ["", "## Graphe des dépendances", "", "```mermaid", "graph LR"]
    used = {c for r in data["concepts"] for c in (r["id"], *r["dépend_de"]) if r["dépend_de"]}
    lines += [f'  c{r["id"]}["{r["id"]} {r["nom"]}"]' for r in data["concepts"] if r["id"] in used]
    lines += [f"  c{d} --> c{r['id']}" for r in data["concepts"] for d in r["dépend_de"]]
    lines += [
        "```",
        "",
        (
            "Une flèche va du concept utilisé vers celui qui l’utilise. Les autres concepts n’utilisent que "
            "le socle commun : clés, journal, facturation, Sync."
        ),
    ]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    data = build()
    (ROOT / "research/program/matrix-t97.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n"
    )
    (ROOT / "docs/MATRIX-T97.md").write_text(page(data), encoding="utf-8", newline="\n")
