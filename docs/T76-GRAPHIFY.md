# Graphify pour AIS, lot T76

## Configuration commune

La carte de travail est [graph.json](../graphify-out/graph.json) et la vue d’ensemble est [GRAPH_REPORT.md](../graphify-out/GRAPH_REPORT.md). Le [registre T76](../research/program/matrix-t76.json) rattache les six produits et les huit modules aux routes et aux droits MCP, conserve les 31 capacités historiques avec leur portée et relie les 22 concepts et Pulse aux preuves. Les 63 entrées Python sont celles du verrou uv, y compris les dépendances conditionnelles. Les effectifs de symboles ne prouvent pas la couverture des tests.

Graphify [v0.9.131](https://github.com/Graphify-Labs/graphify/tree/05849b4d4fca94a4cba8b70501346720246106ed) a été installé côté Codex depuis le commit GitHub indiqué, après un essai du paquet PyPI graphifyy de même version. Le fichier direct_url.json confirme le commit. Les [mentions du projet](https://github.com/Graphify-Labs/graphify/blob/05849b4d4fca94a4cba8b70501346720246106ed/NOTICE) indiquent Apache 2.0 et des contributions antérieures sous MIT. Les exigences ont été examinées et uv pip check a accepté les 66 paquets de l’environnement séparé Python 3.13, incluant MCP et tiktoken. Ce contrôle de compatibilité ne vaut ni audit de sécurité exhaustif, ni attestation de chaque dépendance transitive. Les paquets de Graphify ne sont pas ajoutés aux dépendances de production AIS.

- Claude utilise son installation uv et le serveur graphify de .mcp.json. Claude a confirmé un test stdio et l’installation de sa compétence et de hooks consultatifs.
- Codex utilise le serveur ais-graphify de .codex/config.toml et la compétence de projet ais-graphify. Le lanceur pointe vers le chemin absolu de ce checkout. L’installation automatique Codex, essayée dans un dossier isolé, aurait modifié AGENTS.md et ajouté un hook sans effet. La configuration ciblée laisse les consignes et les hooks de coordination existants intacts.
- Les deux serveurs stdio lisent le même fichier. Aucun port Graphify à exposer. Le banc Codex a testé directement les paramètres de lancement déclarés, la négociation MCP, les outils et les réponses. Les clients déjà ouverts peuvent nécessiter une nouvelle session pour découvrir le serveur. Le CLI fonctionne immédiatement.
- Pas de watch, de hook Git ni d’appel de modèle. Le graphe est dérivé du code local. Ne pas publier les fichiers générés, qui contiennent des noms et des extraits de code. Les documents binaires, les secrets et le frontend restent hors analyse. Les fichiers sans symbole et les liens dynamiques peuvent manquer. Le comptage du rapport de graphe ne mesure pas les tokens réellement économisés.

## Procédure de travail

Pour une question de structure, utiliser query_graph avec un petit budget, puis affected, get_node ou shortest_path. Si le symbole est ambigu, préciser le chemin ou son identifiant. Une recherche de texte exacte peut coûter moins de contexte. Vérifier les lignes utiles avant toute édition. Les liens inférés peuvent être incorrects.

```powershell
.local/t76/env/Scripts/graphify.exe def recheck_feed
.local/t76/env/Scripts/graphify.exe affected backend_engines_transfers_descendants --depth 1
.local/t76/env/Scripts/python.exe scripts/ais_graphify.py status
```

Après des changements importants, désigner un seul responsable dans Agent Sync, réserver graphify-out et vérifier les exclusions. Le responsable lance la commande suivante. Elle exécute l’extraction du code puis la partition locale, sans rendu HTML. Après contrôle des symboles, communiquer le résultat et libérer le bail d’origine. La régénération est explicite, sans surveillance permanente.

```powershell
.local/t76/env/Scripts/python.exe scripts/ais_graphify.py refresh
```

La commande de matrice utilise l’environnement AIS avec le SDK local. Réserver son fichier avant écriture.

```powershell
$env:PYTHONPATH="sdk/python;."
python -m scripts.t76_matrix
```

## Mesure comparative sur AIS

[Mesures unitaires](../research/program/graphify-t76.json) et [protocole exécutable](../scripts/graphify_benchmark.py). Cinq noms de fonctions connus, trois répétitions, ordre alterné. Le banc vérifie le chemin et la ligne de chaque réponse. Le lecteur de fichiers connaît le chemin à l’avance. Les temps de lecture ne comprennent pas le temps de compréhension par une IA. Mesure des textes effectivement renvoyés avec o200k_base, sans prompts, appels d’outils ou facturation de session. Les méthodes sont rejouées sur les mêmes sources après installation. Il n’existe pas de compteur historique apparié avant installation.

| Méthode | Tokens cumulés sur 15 recherches | Temps médian par recherche |
|---|---:|---:|
| Lecture du fichier entier à chaque fois | 48 906 | 0,192 ms |
| Recherche exacte rg, processus distinct | 327 | 35,876 ms |
| MCP get_node, serveur chargé | 687 | 3,422 ms |

Le démarrage du serveur et la première lecture statistique ont pris 1,761 s. Sur ce lot, MCP économise 98,6 % des tokens par rapport à la relecture intégrale, mais consomme 360 tokens de plus que rg. Les médianes à chaud excluent le démarrage. Ces valeurs ne mesurent ni le coût d’une mauvaise piste, ni les recherches architecturales larges, ni la consommation native de Claude ou Codex.

```powershell
.local/t76/env/Scripts/python.exe scripts/graphify_benchmark.py
```

Ajouter --python pour simuler l’absence de rg, --write pour remplacer le rapport après réservation. Le repli Python recherche les mêmes définitions. Vérifier que le cache local o200k_base existe pour une reproduction hors ligne.

## Première application au concept 04

La carte relie descendants à Transfer et à la propagation de Recheck. [Preview](../backend/engines/preview.py) réutilise le tri de Transfer et mémorise les ensembles affectés par scénario. [Neuf tests](../tests/test_preview_engine.py) couvrent entre autres les préconditions de version, les autorisations déclarées, les indisponibilités, le budget et un échec partiel. Comparaison avec SQLite et avec la fermeture de Transfer. Lancer python -m backend.engines.preview avec un document JSON sur l’entrée standard. Les scénarios ne réalisent aucune action et ne donnent aucun droit.

Sur une chaîne synthétique de 512 ressources, 16 alternatives et 17 scénarios, trois passages par version ont donné une médiane de 1 817,56 ms avant mutualisation et 12,65 ms après. Même empreinte observée pour le résultat JSON trié. Les versions initiales valaient a, les remplacements b, chaque alternative i modifiait la ressource 31i, chaque scénario j rendait indisponible la ressource 23j, avec indices de 0 à 15 et un scénario nominal supplémentaire. Coût unitaire 1, budget 100. Ce cas favorise la réutilisation et ne prédit pas les performances chez un fournisseur.
