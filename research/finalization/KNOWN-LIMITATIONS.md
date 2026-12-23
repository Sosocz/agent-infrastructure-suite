# Limites connues et conditions de sortie

1. **Transfer.** Quatre cas sur vingt avec arc masqué donnent des accords erronés au niveau du moteur. Une observation indépendante des parents permet à Packet.consume de refuser une divergence. Sans témoin fiable, une dépendance cachée demeure indétectable. Exiger une intégration de bout en bout avec abstention et une évaluation aveugle indépendante.
2. **Verify.** L’interface de contrôle préventif est interne. Les actions émises hors connecteur restent hors contrôle. Un connecteur doit désactiver les retries implicites. Un refus signé doit être définitif. Aucun renvoi automatique après ambiguïté, y compris si un fournisseur revendique l’idempotence. Les profils de rétention réels et une politique administrée de changement de version restent à valider.
3. **Audit.** Le risque est conditionnel à la population et aux règles du tirage. L’intégrité du manifeste ne prouve ni sa complétude ni la justesse des verdicts. Le budget partagé suppose que l’on reconnaisse la famille. Un changement d’identité sémantique du lot reste à traiter.
4. **Independence, Topology.** Origines manquantes, capacités variables et distributions de durées inconnues limitent les conclusions. Les témoins et les statuts bornent la qualité du résultat dans le modèle choisi. Le dépassement du délai observé est possible même après preuve de faisabilité.
5. **Sync, Supervisor.** Le verrouillage est coopératif. Les clients anciens doivent fournir les epochs pour renouveler un bail actif. Les réservations expirées sont réacquises séparément. Le service d’équipe existant n’a pas été redéployé. Supervisor demeure en pause.
6. **Infrastructure.** OAuth multi-utilisateur validé sur fixtures locales, IdP et clients externes à valider. Readiness liée à 0008, à actualiser à la prochaine migration. Restauration testée sur données synthétiques, sans mesure RPO/RTO. Revue indépendante globale encore requise.
7. **Utilité.** Les 150 paires ne mesurent ni un retour financier ni les gains réels d’équipes autonomes. Manquent les missions terrain indépendantes, une tarification validée et les coûts humains. Les données causales nécessaires à Counterfactual sont absentes.
8. **Distribution.** La provenance statique, les obligations de reliaison et la notice libvips restent à trancher. Les installations hors ligne utilisent des caches préchargés. Les archives de revue sont locales.

## Évolution T72-C3

Le consommateur automatique de référence existe désormais pour l’indexation de textes. Les autres runners exigent une source d’observation propre. La [preuve d’intégration](c3/git.xml) ne couvre pas une mutation concurrente d’un dépôt modifiable pendant sa lecture. Les droits ne valent qu’au contrôle.

Le fournisseur local est un processus HTTP distinct. L’état inconnu peut persister indéfiniment sans preuve signée. Le registre d’effets factice et les droits en mémoire sont des fixtures. Les [mesures](PERFORMANCE-REPORT.md) ne garantissent pas la capacité sous saturation. Les échéances Topology ont toutes été dépassées au rejeu physique. Les [cinq blocages](COMMERCIAL-READINESS.md) conditionnent la décision commerciale.
