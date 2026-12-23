# Reprise après T72-C3

**Ne pas refaire la consolidation.** Vérifier les derniers messages et le registre Agent Sync. T72-C3 et T72-C1 étaient reviewed au dernier relevé. C2 travaillait encore sur T68 et les tests de charge. Ne pas réouvrir les lots approuvés sans nouvelle preuve. Le Supervisor réel reste en pause.

1. Lire [PROGRESS](PROGRESS.md) puis les [blocages](COMMERCIAL-READINESS.md). Pour une revue de chiffres, exécuter `python research/finalization/c3/summarize.py` et `python research/finalization/c3/matrix.py` depuis la racine. Aucune base requise pour ces deux vérifications.
2. Pour de nouvelles mesures, réserver les chemins. Employer une base isolée. Les commandes et sorties sont décrites dans [c3/README](c3/README.md). Ne jamais utiliser la base d’équipe pour les tests. Les résultats d’échec initiaux et les sorties partielles restent archivés.
3. Prochaine mesure utile sur poste stable, isoler la variabilité de p95 Sync. Pour Topology, apprendre séparément les temps de file et de service en concurrence, puis évaluer sur de nouvelles tâches et un délai préengagé. Conserver les vingt dépassements déjà observés dans chaque bras.
4. Si des missions indépendantes sont autorisées, mesurer les coûts humains et de calcul, les tokens facturés et les erreurs avec les mêmes pièces de preuve dans les deux bras. Vérifier l’autorité des traces et l’immutabilité du snapshot. Poursuivre les 50 missions terrain Verify en distinguant les fixtures.
5. Intégrer le guide du consommateur à une prochaine archive sous coordination C1. docs/finalization.md est inclus dans les deux ZIP gelés. Les besoins juridiques, IdP et fournisseurs réels restent ouverts. Aucun déploiement, paiement ou identifiant réel nécessaire pour reprendre les contrôles locaux.

Le résumé des archives conserve l’état observé à la revue. Un changement d’archive impose de comparer ses empreintes avec un nouveau dossier, sans écraser les preuves précédentes.
