"""Build the exhaustive MASTER handoff from the existing interface and evidence matrix."""

import json
import re
from collections import Counter

from scripts.t76_matrix import ROOT, generate

TRACKING = {
    "products": {
        "verify": [
            "partiel",
            "Claude",
            "Qualifier un fournisseur coopératif isolé et mesurer la part d’effets inconnus.",
            "tests/api/test_verify_runtime.py",
            "tests/api/test_t75_pulse_verify.py",
        ],
        "audit": [
            "partiel",
            "Codex1",
            "Valider un parcours d’audit complet avec observations et mesure de coût terrain.",
            "tests/api/test_t86_sdk.py",
            "docs/T88-STATUS.md",
        ],
        "transfers": [
            "partiel",
            "Claude",
            "Prouver la reprise inter-modèle d’une mission avec contrôles observables.",
            "tests/api/test_transfer_resume.py",
            "tests/api/test_transfer_evidence.py",
        ],
        "sync": [
            "terminé",
            "Codex3",
            "Passer la recette multi-agents en cas de perte réseau et de révocation.",
            "tests/api/test_sync_team.py",
            "tests/api/test_exchange.py",
            "docs/T85-STATUS.md",
        ],
        "independence": [
            "partiel",
            "Codex2",
            "Qualifier les causes communes sur cohortes indépendamment documentées.",
            "tests/independent/test_independence_oracle.py",
        ],
        "topology": [
            "partiel",
            "Codex2",
            "Comparer les plans aux temps, coûts et échecs observés en missions répétées.",
            "tests/independent/test_schedule_bounds.py",
            "tests/independent/test_topology.py",
        ],
    },
    "legacy": {
        "coverage": [
            "terminé",
            "Codex1",
            "Mesurer le coût et la couverture sur des dépôts indépendants.",
            "tests/test_math.py",
        ],
        "contracts": [
            "terminé",
            "Codex1",
            "Tester les traces d’un exécuteur tiers avec annulation définitive.",
            "tests/api/test_runtime_role.py",
        ],
        "economics": [
            "partiel",
            "Codex3",
            "Rapprocher le journal des charges avec des reçus externes réels et consentis.",
            "tests/independent/test_t73_c2_economics.py",
        ],
        "failures": [
            "terminé",
            "Codex1",
            "Évaluer la comparaison sur cohortes dont les observations manquantes sont documentées.",
            "research/integration/astra-c1/inventory.json",
        ],
        "datasets": [
            "terminé",
            "Codex1",
            "Tester l’attestation de provenance et de licence sur un jeu de données volontaire.",
            "research/integration/astra-c1/inventory.json",
        ],
        "transfers": [
            "partiel",
            "Claude",
            "Valider une reprise avec modification de modèle et obligations vérifiées.",
            "tests/api/test_transfer_delta.py",
            "tests/api/test_transfer_resume.py",
        ],
        "experiments": [
            "partiel",
            "Codex1",
            "Qualifier des replays avec environnement exporté et répétitions.",
            "research/integration/astra-c1/inventory.json",
        ],
        "knowledge": [
            "terminé",
            "Codex3",
            "Éprouver le catalogue avec des sources révisées et propriétaires différents.",
            "tests/api/test_source_catalog.py",
        ],
    },
    "cap": [
        ["terminé", "Codex1", "Ajouter un cas de couverture sur preuves de terrain."],
        [
            "terminé",
            "Codex1",
            "Vérifier la réparation d’obligations sur trace d’exécuteur coopératif.",
        ],
        ["partiel", "Codex3", "Rapprocher relevés externes, charges tardives et corrections."],
        ["terminé", "Codex1", "Mesurer la représentativité des comparaisons de cohortes."],
        ["partiel", "Claude", "Étendre la reprise attestée au-delà de l’indexeur clos."],
        ["terminé", "Codex1", "Qualifier les attestations de droits et de provenance distinctes."],
        ["partiel", "Codex1", "Rejouer les environnements exportés et quantifier la variabilité."],
        [
            "terminé",
            "Codex3",
            "Mesurer la fraîcheur sur sources corrigées, les observations restent déclarées.",
        ],
        ["partiel", "Claude", "Vérifier les reçus indépendants d’un fournisseur coopératif."],
        ["partiel", "Codex2", "Valider le plan sur des latences et coûts observés."],
        ["partiel", "Codex2", "Tester des sources à causes communes documentées."],
        ["partiel", "Codex2", "Distinguer propagation de structure et corrélation empirique."],
        ["partiel", "Claude", "Mesurer les obligations perdues lors d’une reprise inter-modèle."],
        [
            "terminé",
            "Codex3",
            "Tester l’idempotence de bout en bout avec une issue de transaction ambiguë.",
        ],
        ["partiel", "Claude", "Tester la prévention à la frontière d’un exécuteur coopératif."],
        [
            "partiel",
            "Codex3",
            "Qualifier la réconciliation multisource au-delà de la correction par flux.",
        ],
        ["partiel", "Codex2", "Vérifier les hypothèses de risque séparément par protocole."],
        ["partiel", "Claude", "Tester les conflits de sortie et la reprise de bail concurrente."],
        ["partiel", "Codex2", "Valider hors échantillon sur des missions réelles et révisions."],
        ["partiel", "Claude", "Piloter les compensations explicites d’un fournisseur coopératif."],
        ["partiel", "Codex2", "Qualifier des dépendances incomplètes avec des cas connus."],
        ["partiel", "Claude", "Consolider la décision commune sous partition et reconnexion."],
        [
            "absent",
            "Codex2",
            "Séparer observations, interventions et identification causale avant toute estimation.",
        ],
        ["partiel", "Codex2", "Comparer allocations déclarées à l’usage et aux délais observés."],
        ["partiel", "Codex2", "Tester le plan borné avec coûts et limites observés."],
        [
            "partiel",
            "Claude",
            "Exiger un contrôle côté exécuteur et mesurer l’effet d’une révocation.",
        ],
        ["partiel", "Codex2", "Qualifier la dérive sur séries concrètes à risques pré-déclarés."],
        [
            "partiel",
            "Codex2",
            "Tester le quorum avec corrélations connues et observateurs indépendants.",
        ],
        [
            "partiel",
            "Claude",
            "Valider séparation et provenance sur une mission à plusieurs opérateurs.",
        ],
        ["terminé", "Codex3", "Mesurer disponibilité et conflits sur équipes locales réelles."],
        ["terminé", "Soso", "Maintenir Supervisor en pause selon la décision active."],
    ],
    "concepts": [
        [
            "partiel",
            "Claude",
            "Tester l’attestation d’effet d’un fournisseur coopératif et le mode inconnu.",
        ],
        ["terminé", "Codex3", "Mesurer la réévaluation sur un flux terrain avec révisions."],
        ["partiel", "Codex3", "Qualifier Signal v2 en montée, en RLS et sous forte charge."],
        [
            "terminé",
            "Codex1",
            "Comparer les verdicts à des opérations déclarées par un fournisseur coopératif.",
        ],
        [
            "terminé",
            "Codex3",
            "Tester un graphe de conclusions soumis à plusieurs révisions de sources.",
        ],
        ["terminé", "Codex2", "Éprouver les contrats sur hypothèses et budgets observés."],
        [
            "partiel",
            "Codex3",
            "Concevoir puis piloter la fédération avec provenance et licences vérifiables.",
        ],
        [
            "partiel",
            "Codex1",
            "Qualifier demande, collecte et validation indépendante de la mesure.",
        ],
        [
            "terminé",
            "Claude",
            "Mesurer la valeur du pooling consensuel sur des cohortes comparables.",
        ],
        [
            "partiel",
            "Codex2",
            "Comparer paquets de connaissances et référence texte sur missions réelles.",
        ],
        ["partiel", "Codex2", "Étendre le replay exact au-delà de l’arithmétique déclarée."],
        [
            "partiel",
            "Codex3",
            "Évaluer la confiance dans l’hôte et le risque des requêtes répétées.",
        ],
        [
            "partiel",
            "Codex1",
            "Qualifier fédération, annonces révoquées et observation de disponibilité.",
        ],
        [
            "partiel",
            "Codex3",
            "Mesurer la famine et les rafales aux fenêtres avec des agents réels.",
        ],
        [
            "partiel",
            "Codex3",
            "Qualifier réplication régionale, invalidation et traitement du cache froid.",
        ],
        [
            "partiel",
            "Claude",
            "Qualifier Flow distribué avec visibilité cohérente en cas de partition.",
        ],
        [
            "partiel",
            "Claude",
            "Qualifier confinement d’exécution et transfert d’état sous enveloppe Flow.",
        ],
        ["partiel", "Codex3", "Intégrer un inventaire authentifié au contrôle des ressources."],
        [
            "terminé",
            "Codex1",
            "Tester le replay après arrêt et divergence fournisseur dans un parcours complet.",
        ],
        [
            "partiel",
            "Codex1",
            "Valider les échanges en équipe réelle avec mesure du coût et délais.",
        ],
        ["partiel", "Codex1", "Intégrer preuves, niveaux et révocation sur une mission déléguée."],
        [
            "expérimental",
            "Claude",
            "Éprouver une tâche informationnelle préenregistrée sans bloquer Transfer.",
        ],
    ],
}

STATUSES = ("terminé", "partiel", "absent", "expérimental")
INVENTORY = "research/integration/astra-c1/inventory.json"
PATH = r"(?:tests|docs|research|integrations)/[\w/.-]+\.(?:py|md|json|mjs)\b"
CAP_EVIDENCE = {
    9: ["tests/api/test_verify_runtime.py"],
    19: [
        "tests/api/test_pulse_prediction_api.py",
        "research/program/results/pulse-prediction-t86.json",
    ],
    23: ["tests/independent/test_observation.py"],
    24: ["tests/api/test_exchange.py", "tests/api/test_allocation_api.py"],
    25: ["tests/api/test_psychometrics_api.py", "research/program/results/psychometrics-t87.json"],
    26: ["tests/api/test_t79_client.py", "docs/T79-STATUS.md"],
    27: ["tests/test_pulse_anytime.py", "research/validation/c2-flow-v2.md"],
    28: ["tests/independent/test_quorum.py"],
    30: ["tests/api/test_sync_team.py", "tests/api/test_t83_registry.py", "docs/T85-STATUS.md"],
    31: ["docs/agent-supervisor.md"],
}


def paths(*sources):
    found = re.findall(PATH, " ".join(sources))
    return list(dict.fromkeys(source for source in found if (ROOT / source).is_file()))


def tracking(info, evidence):
    status, owner, todo, *_ = info
    if status not in STATUSES or not evidence:
        raise ValueError(f"untracked status or evidence: {info}")
    return {"état": status, "responsable": owner, "reste": todo, "preuves": evidence}


def product_rows(contracts, assignments):
    if contracts.keys() != assignments.keys():
        raise ValueError("product tracker and contract groups differ")
    return [
        {"nom": name, **tracking(assignments[name], paths(*assignments[name][3:])), **contract}
        for name, contract in contracts.items()
    ]


def concept_row(item, assignment):
    current = item.get("current_evidence", {})
    evidence = paths(*current.get("tests", []), *current.get("evidence", []), item.get("test", ""))
    return {
        "id": item["id"],
        "nom": item["name"],
        **tracking(assignment, evidence or ["research/program/concepts-t75.json"]),
        "interface": current.get("interfaces", []),
        "périmètre": current.get("scope", item.get("artefact", "")),
        "limite": item.get("missing", ""),
    }


def master():
    current = generate()
    capabilities = current["capabilities"]
    if [row["id"] for row in capabilities] != list(range(1, 32)):
        raise ValueError("expected 31 historical capabilities")
    if [row["id"] for row in current["concepts"]] != [f"{i:02}" for i in range(1, 23)]:
        raise ValueError("expected 22 strategic concepts")
    rows = []
    for item, planned in zip(capabilities, TRACKING["cap"], strict=True):
        ident = item["id"]
        evidence = paths(*CAP_EVIDENCE.get(ident, ()), item["evidence_t73"])
        scope = item.get("current_evidence", {})
        rows.append(
            {
                "id": ident,
                "nom": item["name"],
                **tracking(planned, evidence or [INVENTORY]),
                "périmètre": scope.get("scope", ""),
                "limite": scope.get("limit", item["limits_t73"]),
                "validation_historique": item["evidence_t73"],
                "interface": scope.get("route"),
            }
        )
    return {
        "lot": "T88",
        "qualification": "T85 archivé et qualifié. T86 à T88 ciblés sur serveur local.",
        "archives_locales": {
            "T78": ".local/releases/t78/SHA256SUMS.release",
            "T79": ".local/releases/t79/SHA256SUMS.release",
            "T85": ".local/releases/t85/SHA256SUMS.release",
        },
        "statuts": {
            "terminé": "Périmètre local documenté disponible et testé.",
            "partiel": "Chemin opérationnel avec critères du MASTER encore ouverts.",
            "absent": "Aucun moteur qualifié pour la fonction visée.",
            "expérimental": "Hypothèse ou bénéfice produit non établi.",
        },
        "produits": product_rows(current["products"], TRACKING["products"]),
        "historiques": product_rows(current["legacy"], TRACKING["legacy"]),
        "capacités": rows,
        "concepts": [
            concept_row(item, planned)
            for item, planned in zip(current["concepts"], TRACKING["concepts"], strict=True)
        ],
        "pulse": concept_row(
            current["pulse"],
            (
                "partiel",
                "Claude",
                "Qualifier des missions de bout en bout et calibrer la prédiction sur des données observées.",
            ),
        ),
    }


def page(data):
    lines = [
        "# Matrice de finalisation du MASTER ENGINEERING V2",
        "",
        "État au lot T88. La version suivante est [MATRIX-T97.md](MATRIX-T97.md).",
        "",
        data["qualification"],
        "",
        (
            "Les statuts portent sur le périmètre démontré par les preuves de la ligne. "
            "Les comptes producteurs et observateurs restent distincts selon les règles de chaque produit."
        ),
        "",
    ]
    for status, description in data["statuts"].items():
        lines.append(f"- **{status.capitalize()}** · {description}")
    lines.append("")
    for key, title in (
        ("produits", "Six produits"),
        ("historiques", "Huit modules historiques"),
        ("capacités", "Trente et une capacités historiques"),
        ("concepts", "Vingt-deux concepts stratégiques"),
        ("pulse", "AIS Pulse"),
    ):
        rows = [data[key]] if key == "pulse" else data[key]
        tally = Counter(row["état"] for row in rows)
        lines.extend(
            [
                f"## {title}",
                "",
                " · ".join(f"{tally[state]} {state}" for state in STATUSES if tally[state]),
                "",
                "| Élément | État | Responsable | Preuves | Travail restant |",
                "| --- | --- | --- | --- | --- |",
            ]
        )
        for row in rows:
            name = f"{row['id']} — {row['nom']}" if "id" in row and key != "pulse" else row["nom"]
            links = ", ".join(
                f"[{ROOT.joinpath(source).name}](../{source})" for source in row["preuves"][:3]
            )
            lines.append(
                f"| {name} | {row['état']} | {row['responsable']} | {links} | {row['reste']} |"
            )
        lines.append("")
    lines.append(
        "La [matrice JSON](../research/program/matrix-t88.json) contient aussi les interfaces, "
        "les preuves complémentaires et les limites techniques."
    )
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    data = master()
    (ROOT / "research/program/matrix-t88.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    (ROOT / "docs/MASTER-MATRIX.md").write_text(page(data), encoding="utf-8", newline="\n")
