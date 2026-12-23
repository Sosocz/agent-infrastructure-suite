# Journal de clôture T72-C3 · 16 décembre 2026

Codex3, responsable Transfer et Sync. Codex1 coordonne et a approuvé T72-C3 sur Agent Sync. Le rapport enregistré porte le SHA-256 `75ecaa83ddf09830b50274efc19e737dc5b6b619f401cf6eab56e17e6b3ee525`. La recette archivée et les compléments ci-dessous restent distincts.

| Étape | Fichiers et preuves | Décision |
|---|---|---|
| Référence | [155 empreintes et environnement](c3/baseline.json), [427 tests](validated.xml), [mesures](c3-before.json) | Reprise sans refonte. Base ais_c3_t72_test distincte. |
| Transfer | integrations/transfer/resume.py, tests/api/test_transfer_resume.py, [échec de périmètre](c3/scope-red.xml), [résolution](c3/scope.xml) | Refuser les recettes sans trace avant lecture. Restituer uniquement le résultat de consume. |
| Sync | integrations/agent_team/team.py, tests/api/test_agent_team_continuity.py, [alias et epoch](c3/red.xml), [reprise obsolète](c3/stale-red.xml), [régression](c3/regression.xml) | Conserver le serveur groupé. Aucune modification du hook requise. |
| Intégration C1 | research/validation/t72-c3/provider.py, tests/api/test_t72_provider.py, [coupures](c3/provider.xml), [API](c3/regression.xml), [révision](c3/control.json) | Contrats locaux acceptés. Revue technique de C3, validation formelle de C1 par C2. |
| Revue C2 | [échantillonnage et campagnes](c3/cross.xml), [certificats](c3/certificates.xml), [Verify et OAuth](c3/regression.xml) | Concordance dans les domaines testés. Maintenir les limites des familles et des autorités. |
| Opérations | [données et protocoles](c3/README.md), [performances](PERFORMANCE-REPORT.md), [validation](VALIDATION-REPORT.md) | Préserver aussi les résultats défavorables. Aucun ROI démontré. |
| Dossier | [rapport soumis](FINAL-REPORT.md), [matrice](CAPABILITY-MATRIX.json), [inventaire des ZIP](c3/archives.json) | Contrôle indépendant du candidat local. Aucun visa commercial. |

## Compléments séparés du rapport soumis

- [Interruptions forcées](c3/stops.jsonl). Vingt et un processus producteurs arrêtés volontairement avant ou après la persistance de la trace. Documents locaux, sept conditions répétées trois fois, ordre randomisé. Décisions identiques à l’oracle pour Transfer et le témoin hash + DAG + ACL recevant la même trace, 21/21. Témoin sans trace, 15/21 et douze réemplois sans justification suffisante. Zéro recalcul inutile selon cet oracle. Médianes de consommation 64,32 ms pour Transfer, 4,81 ms pour le témoin enrichi, 5,04 ms pour le témoin initial. Les coûts d’acquisition et d’export sont séparés. Le témoin enrichi reproduit les contrôles utiles à ces cas sur fichiers locaux. Il n’implémente pas les contrats distants. La trace apporte l’information discriminante.
- [Quatre tests C2](c3/secondary.xml) relus et exécutés. 32 masques d’accès, graphe en diamant, mutations d’entrées, quatre journaux concurrents, lots inversés et renouvellement de 64 ressources. Cinq requêtes avec set_config, quatre après.
- [Cinq tests moteurs C2](c3/bounds.xml) relus et exécutés. 60 petits graphes comparés à CP-SAT pour le packing, 20 modèles × 11 échéances pour construire les frontières exhaustives. Origines maximales 4 096 nœuds, 512 preuves. Chaîne maximale 128 tâches et 1 024 options, repli et admission bornée. Les tailles maximales testées ne représentent pas tous les graphes difficiles de même taille.
- [Résumé calculable](c3/summary.json) par [summarize.py](c3/summarize.py). Aucune addition des suites qui se recouvrent. Gel du code produit et du rapport soumis conservé.
