---
name: ais-graphify
description: Navigation du code AIS avec la carte locale commune à Claude et Codex. Pour les recherches de dépendances, de composants réutilisables et d’impact dans AIS.
---

Depuis la racine AIS, interroger ais-graphify par MCP (graph_stats, query_graph, affected, shortest_path). Limiter le budget des réponses et vérifier les lignes utiles dans les sources. Pour une définition précise, lancer `.local/t76/env/Scripts/graphify.exe def NOM`. Pour une vue générale, consulter graphify-out/GRAPH_REPORT.md. Les relations inférées sont des pistes à confirmer.

Après un changement important, coordonner la réservation de graphify-out avec Claude dans Agent Sync. Exécuter `.local/t76/env/Scripts/python.exe scripts/ais_graphify.py refresh` une fois. Vérifier la présence des nouveaux symboles. Libérer le bail avec son reçu d’origine et indiquer les tests au relecteur. Aucun mode watch, aucune extraction sémantique ou connexion à un modèle externe. Préserver les exclusions du frontend, des secrets et des archives. Ne pas modifier les hooks ou comptes. Le graphe ne remplace ni les tests ni l’accord d’un relecteur.
