"""Final local matrix of the 22 concepts and 31 capabilities (T98).

Starts from the T97 matrix, which stays unchanged, and adds the T98 work, the sources, the open-source
components and the origin of each concept. Rules are checked by tests/test_t98_matrix.py.

Run: python -m scripts.t98_matrix
"""

import json

from scripts import t97_matrix as t97

ROOT, RESULTS = t97.ROOT, t97.RESULTS
ORIGIN = {
    "assemblage": "méthode publiée, code et intégration AIS",
    "interne": "conception AIS sur PostgreSQL, sans nouveauté scientifique revendiquée",
    "hypothèse": "hypothèse non validée, offerte seulement à titre expérimental",
}
PG = "PostgreSQL, SQLAlchemy, psycopg"
CRYPTO = "cryptography"
SOURCES = {
    "ville": ("Confidence sequences", "https://arxiv.org/abs/1810.08240"),
    "edetect": ("Shin, Ramdas, Rinaldo, e-detectors", "https://arxiv.org/abs/2203.03532"),
    "ddg": ("Canonne, Kamath, Steinke", "https://arxiv.org/abs/2004.00010"),
    "zcdp": ("Bun, Steinke, zCDP", "https://arxiv.org/abs/1605.02065"),
    "secagg": ("Bonawitz et al., secure aggregation", "https://arxiv.org/abs/1611.04482"),
    "ddgm": ("Kairouz, Liu, Steinke", "https://arxiv.org/abs/2102.06387"),
    "gossip": ("Gossip, Certificate Transparency", "https://arxiv.org/abs/1806.08817"),
    "merkle": ("RFC 9162", "https://www.rfc-editor.org/rfc/rfc9162.html"),
    "jcs": ("RFC 8785", "https://www.rfc-editor.org/rfc/rfc8785.html"),
    "http": ("RFC 9110", "https://www.rfc-editor.org/rfc/rfc9110.html"),
    "cache": ("RFC 9111", "https://www.rfc-editor.org/rfc/rfc9111.html"),
    "beir": ("BEIR", "https://arxiv.org/abs/2104.08663"),
    "build": (
        "Build Systems à la Carte",
        "https://www.microsoft.com/en-us/research/publication/build-systems-la-carte",
    ),
    "tail": ("The Tail at Scale", "https://research.google/pubs/pub40801/"),
    "prov": ("W3C PROV-O", "https://www.w3.org/TR/prov-o/"),
    "a2a": ("A2A", "https://github.com/a2aproject/A2A"),
    "sfq": ("Goyal, Vin, Cheng, Start-time Fair Queueing, SIGCOMM 1996", None),
    "ttc": (
        "Top trading cycles",
        "https://willsandholtz.github.io/research/sandholtztai_shapleyscarf.pdf",
    ),
}
# concept: (origin, sources, open-source components beyond the common base)
BASIS = {
    "01": ("interne", ["merkle", "jcs"], [CRYPTO, "securesystemslib"]),
    "02": ("assemblage", ["build"], []),
    "03": ("interne", ["http"], []),
    "04": ("interne", [], []),
    "05": ("assemblage", ["build"], []),
    "06": ("assemblage", ["ville"], []),
    "07": ("assemblage", ["gossip", "jcs"], [CRYPTO]),
    "08": ("interne", [], []),
    "09": ("interne", [], []),
    "10": ("assemblage", ["beir"], []),
    "11": ("interne", ["merkle"], []),
    "12": ("assemblage", ["ddg", "zcdp", "secagg", "ddgm"], [CRYPTO]),
    "13": ("interne", ["a2a"], []),
    "14": ("assemblage", ["sfq"], []),
    "15": ("assemblage", ["tail", "cache"], ["httpx"]),
    "16": ("interne", [], []),
    "17": ("interne", [], []),
    "18": ("interne", [], []),
    "19": ("interne", ["prov"], []),
    "20": ("assemblage", ["ttc"], []),
    "21": ("assemblage", ["edetect"], []),
    "22": ("hypothèse", [], []),
}
LEVEL5 = {"14": "attention-t98.json"}
NEW = {
    "08": {
        "ajouté": "Chaîne complète : demande datée, relevé par l’agent qui tient la tâche, second relevé par un relecteur distinct, puis comparaison exacte. Depuis le 24/12, tolérance numérique facultative, inscrite dans le contrat haché et comparée en décimal exact.",
        "limite": "AIS compare deux relevés déclarés et ne mesure rien lui-même. Aucun achat ni envoi automatique.",
        "reste": "Essayer avec des capteurs ou sources réels et indépendants.",
        "preuves": [
            "tests/api/test_observation_measurements.py",
            "tests/api/test_observation_tolerance.py",
        ],
    },
    "11": {
        "ajouté": "Opérations sur ensembles de bits (et, ou, ou exclusif) dans le calcul rejouable. Depuis le 25/12, opérations ordonnées : différence, quotient, reste, égalité, comparaison et choix conditionnel, sans changer les empreintes déjà émises.",
        "limite": "Arithmétique entière déclarée. Le gain dépend des expressions répétées. Une simple mise en cache est plus rapide si la preuve et le rejeu ne servent pas.",
        "reste": "Trouver un calcul réel d’un utilisateur où la preuve et le rejeu servent.",
        "preuves": [
            "tests/independent/test_computation_bitsets.py",
            "tests/independent/test_computation_ordered.py",
        ],
    },
    "13": {
        "ajouté": "Noms d’agents enregistrés à la création de l’espace et, depuis le 25/12, modifiables par un gestionnaire, avec recherche d’un agent ou d’une capacité dans tous les espaces de l’appelant, dernière activité observée, disponibilité déclarée, carte A2A confirmée par la fédération.",
        "limite": "Noms propres à un espace : deux espaces peuvent donner un nom à deux agents. La disponibilité est déclarée, pas garantie. Trouver un agent ne donne aucun droit.",
        "reste": "Essayer entre deux organisations réelles.",
        "preuves": [
            "tests/api/test_directory.py",
            "tests/api/test_registry_activity.py",
            "tests/api/test_a2a_cache_c3.py",
        ],
    },
    "17": {
        "ajouté": "Point de reprise de 64 Kio au plus, lisible une fois le flux repris, seulement par son détenteur courant et avec empreinte vérifiée. Depuis le 24/12, exécuteur facultatif : conteneur Docker sans réseau, système en lecture seule, sans privilèges, utilisateur 65534, mémoire, processus et durée bornés, entrées vérifiées par empreinte.",
        "limite": "Pas de migration d’un processus vivant entre machines. Isolation Docker seulement : aucun runtime renforcé (gVisor, Kata) essayé.",
        "reste": "Essayer l’exécuteur avec un runtime renforcé et sur une machine Linux distante.",
        "preuves": ["tests/test_executor_docker.py", "tests/api/test_executor.py"],
    },
    "03": {
        "ajouté": "Depuis le 24/12, lecture avec attente bornée (paramètre wait, 10 s au plus) sur les flux Signal et la boîte Sync, dans l’API, les SDK Python et TypeScript et MCP.",
        "limite": "Pas d’envoi vers une adresse du client (choix de sécurité). Attente bornée à 10 s et 4 lecteurs simultanés par processus. Flux limité à 2048 événements.",
        "reste": "Mesurer l’attente longue sous charge réelle de clients.",
        "preuves": ["tests/api/test_long_poll.py"],
    },
    "16": {
        "ajouté": "Depuis le 24/12, exécuteur facultatif (integrations/executor) : une action ne s’exécute que sous claim Sync à l’époque courante, avec un permis Autonomy pour ses octets exacts, dans un conteneur Docker isolé ; le résultat est soumis avec la même époque. Depuis le 25/12, il renouvelle le bail pendant l’exécution, arrête le conteneur si le claim est perdu, et suit un flux AIS : suspension et reprise réelles du processus, arrêt à l’annulation.",
        "limite": "Un processus suspendu reste sur sa machine. Si l’exécuteur est tué, son conteneur reste jusqu’à ce que l’opérateur le retire. Contrôle logique dans une seule base PostgreSQL.",
        "reste": "Faire tourner l’exécuteur chez un utilisateur réel sur ses propres tâches.",
        "preuves": ["tests/api/test_executor.py", "tests/test_executor_docker.py"],
    },
    "18": {
        "ajouté": "Inventaire authentifié : enregistré par un gestionnaire, daté par le serveur, puis comparé aux réservations courantes. Depuis le 25/12, connecteur Docker en lecture seule (integrations/inventory) : conteneurs, volumes et réseaux réellement présents, comparés aux baux.",
        "limite": "Les étiquettes sont écrites par le créateur de la ressource. Aucune suppression automatique. Docker seulement, aucun connecteur vers un hébergeur.",
        "reste": "Observer une machine réelle en service ; écrire le connecteur d’un hébergeur avec un compte chez lui.",
        "preuves": ["tests/api/test_inventory.py", "tests/test_inventory_docker.py"],
    },
    "19": {
        "ajouté": "Rejeu accessible par MCP et vérifié après redémarrage du serveur.",
        "limite": "Rejoue le journal AIS et la décision, pas l’exécution du modèle ni celle du fournisseur.",
        "reste": "Tester une divergence réelle d’un fournisseur.",
        "preuves": ["tests/api/test_replay_restart.py", "tests/api/test_mcp.py"],
    },
    "22": {
        "ajouté": "Adaptateur expérimental facultatif dans Transfer : signature relative d’un vecteur, calculée chez le client, en Python et TypeScript.",
        "mesure": "Essai synthétique au critère fixé d’avance : 256 cibles sur 256 retrouvées, mais avec 24 octets contre 3 pour l’envoi direct des attributs. Critère non atteint.",
        "limite": "Aucun avantage démontré sur l’envoi du texte ou de la réponse, dans aucune des six paires essayées. AIS vérifie l’intégrité, pas le sens.",
        "reste": "Trouver une tâche où le procédé bat l’envoi direct. Sinon, le garder expérimental.",
        "preuves": ["tests/api/test_latent_artifact.py", "tests/test_latent_transfer.py"],
    },
    "21": {
        "ajouté": "Niveaux gagnés par preuves séquentielles, permis à usage unique, audit aléatoire, rétrogradation, expiration. Depuis le 24/12, l’exécuteur rachète le permis avec l’empreinte de l’action avant tout lancement. Depuis le 25/12, courses mesurées contre PostgreSQL : 40 rachats lancés en même temps qu’une réinitialisation, et une clé révoquée pendant une série de rachats ; aucun permis utilisé après le retrait.",
        "limite": "Simulation pour les taux de promotion. Sous dérive, la règle des 30 succès coûte moins (3 450 contre 4 650). L’exécuteur exige le permis et n’exécute que les octets autorisés, une fois ; les effets hors du conteneur ne sont pas couverts.",
        "reste": "Mesurer les taux de promotion et les courses avec un exécuteur en service chez un utilisateur réel.",
        "preuves": ["tests/api/test_autonomy_api.py", "tests/api/test_executor.py"],
    },
    "12": {
        "ajouté": "Statistiques bruitées avec budget zCDP. Depuis T98, somme sécurisée : chaque participant masque son vecteur et ajoute sa part de bruit, l’hôte ne lit que le total bruité.",
        "limite": "Les entrées ne sont pas vérifiées : un participant peut fausser le total. Les vérifier demande un second serveur indépendant, donc un partenaire. Aucune revue cryptographique externe. L’hôte peut interrompre un tour ou publier un faux total.",
        "reste": "Faire relire le protocole par un cryptographe, puis essayer entre organisations réelles.",
        "preuves": ["tests/api/test_secure_sum_api.py", "tests/independent/test_secure_sum.py"],
    },
    "14": {
        "ajouté": "File équitable au choix : part pondérée par priorité, seau à jetons, attente bornée quelle que soit la charge des autres priorités.",
        "mesure": "À 1,5 fois la capacité, 100 % des demandes de priorité 0 servies avant échéance contre 11 % en priorité stricte. Borne respectée sur 22 069 demandes. Trois des six critères fixés avant l’essai ne sont pas atteints, voir T98-STATUS.md.",
        "limite": "Charges simulées. La priorité 9 attend plus longtemps en surcharge.",
        "reste": "Mesurer avec des personnes qui répondent réellement.",
        "preuves": ["tests/api/test_attention.py"],
    },
}


def build():
    data = t97.build()
    for row in data["concepts"]:
        n = row["id"]
        row.update({k: v for k, v in NEW.get(n, {}).items() if k != "preuves"})
        row["preuves"] = list(dict.fromkeys([*NEW.get(n, {}).get("preuves", []), *row["preuves"]]))
        if n in LEVEL5:
            row["niveau"] = 5
        first = RESULTS + t97.C5.get(n, LEVEL5.get(n, "")) if row["niveau"] == 5 else None
        if first:
            row["preuves"] = [first, *(p for p in row["preuves"] if p != first)]
        origin, sources, components = BASIS[n]
        row.update(
            origine=origin,
            références=[dict(zip(("titre", "lien"), SOURCES[s], strict=True)) for s in sources],
            composants_libres=[] if n == "22" else [PG, *components],
        )
    return {**data, "lot": "T98", "base": "research/program/matrix-t97.json", "origines": ORIGIN}


def page(data):
    levels = [r["niveau"] for r in data["concepts"]]
    tally = ", ".join(f"{levels.count(n)} au niveau {n}" for n in sorted(set(levels), reverse=True))
    lines = [
        "# Matrice officielle des 22 concepts · T98",
        "",
        "Mise à jour du 24/12/2026 : exécuteur isolé (16, 17, 21), attente bornée (03), tolérance numérique (08). Mise à jour du 25/12/2026 : opérations ordonnées (11), noms modifiables et recherche (13), suspension et reprise réelles d’un processus (16), inventaire Docker (18), courses de révocation (21). Niveaux inchangés : ces ajouts attendent une validation terrain.",
        "",
        "Page produite par `python -m scripts.t98_matrix`. Échelle : "
        + ", ".join(f"{k} {v}" for k, v in data["échelle"].items())
        + ".",
        "",
        (
            f"Concepts : {tally}. Aucun ne dépasse 5 : les niveaux 6 à 8 demandent une revue de sécurité "
            "par un tiers, une charge prolongée et des missions externes."
        ),
        "",
        "**Aucune innovation scientifique originale n’est démontrée ni revendiquée.**",
        "",
        "Les liens vers les tests et résultats s’ouvrent dans le dépôt de développement.",
        "",
        "| Origine | Sens | Concepts |",
        "|---|---|---|",
    ]
    for key, meaning in data["origines"].items():
        ids = ", ".join(r["id"] for r in data["concepts"] if r["origine"] == key)
        lines.append(f"| {key} | {meaning} | {ids} |")
    lines += [
        "",
        "| Concept | Niveau | État | Origine | Preuves | Prochaine action |",
        "|---|---|---|---|---|---|",
    ]
    for r in data["concepts"]:
        proofs = ", ".join(f"[{p.rsplit('/', 1)[-1]}](../{p})" for p in r["preuves"][:3])
        lines.append(
            f"| {r['id']} {r['nom']} | {r['niveau']} | {r['état']} | {r['origine']} | {proofs} "
            f"| {r['reste']} |"
        )
    lines += ["", "## Détail par concept", ""]
    for r in data["concepts"]:
        lines += [f"### {r['id']} {r['nom']}", ""]
        for label, key in (("Contenu", "ajouté"), ("Résultat", "mesure"), ("Limite", "limite")):
            if r[key]:
                lines.append(f"- {label} : {r[key]}")
        links = ", ".join(
            f"[{s['titre']}]({s['lien']})" if s["lien"] else s["titre"] for s in r["références"]
        )
        lines.append(f"- Références : {links or 'aucune source externe retenue'}")
        lines.append(f"- Composants libres : {', '.join(r['composants_libres']) or 'aucun'}")
        lines.append("")
    lines += [
        "Les 31 capacités gardent leur niveau : voir [MATRIX-T97.md](MATRIX-T97.md#capacités).",
        "",
        (
            "Composants communs à tous les services : FastAPI, Uvicorn, Pydantic, Alembic, OpenTelemetry. "
            "Licences dans [third-party-licenses](../third-party-licenses)."
        ),
    ]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    data = build()
    (ROOT / "research/program/matrix-t98.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n"
    )
    (ROOT / "docs/MATRIX.md").write_text(page(data), encoding="utf-8", newline="\n")
