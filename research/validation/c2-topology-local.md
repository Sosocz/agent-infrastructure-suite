# Topology T90 · Exécution coopérative locale

Le banc utilise huit calculs SHA-256 synthétiques reliés par un DAG. Trois slots
locaux calculent le même digest avec différentes tailles de blocs. Les coûts
sont des unités abstraites déclarées, proportionnelles au nombre de calculs et
au tarif fictif du slot. Les 24 combinaisons tâche/slot sont mesurées cinq fois
après deux échauffements. Les médianes arrondies au milliseconde supérieur sont
figées dans le modèle soumis au solveur. Les dépendances et la capacité d'un
calcul par slot sont effectivement respectées à l'exécution. Chaque résultat est
comparé à son digest de référence. Le délai cible de 36 ms est déterminé après
calibration et avant les exécutions. Les mesures de temps incluent l'attente
des dépendances et l'interférence entre workers.

| Plan | Coût déclaré | Durée modèle | Médiane réelle | Délai réel respecté | Digests exacts |
| --- | ---: | ---: | ---: | ---: | ---: |
| CP-SAT optimal | 62 | 36 ms | 38,01 ms | 1/10 | 10/10 |
| Heuristique classique | 72 | 31 ms | 32,79 ms | 10/10 | 10/10 |

Le modèle d'optimisation est correct sur l'objectif déclaré. Les durées
calibrées isolément sous-estiment cependant le temps du plan en situation de
concurrence. L'optimalité du modèle déterministe ne confère donc aucune garantie
de délai d'exécution. La comparaison via API réelle, MCP et SDK Python reproduit
le reçu et l'objectif 62 unités, 36 ms.

Une expérience de suivi, motivée par le premier échec, utilise le même modèle
figé et réserve 15 % du délai de 36 ms pour la variation réelle. Le délai de
planification est alors de 30 ms. Dix nouvelles paires alternées par plan,
après deux échauffements, donnent les résultats suivants.

| Plan | Coût déclaré | Durée modèle | Médiane réelle | Délai réel respecté |
| --- | ---: | ---: | ---: | ---: |
| CP-SAT initial | 62 | 36 ms | 40,75 ms | 0/10 |
| Heuristique classique | 72 | 31 ms | 32,42 ms | 9/10 |
| CP-SAT avec marge | 72 | 30 ms | 32,31 ms | 10/10 |

Les trente exécutions de suivi produisent les digests exacts. La marge corrige
le comportement observé dans ce cas particulier, au même coût que l'heuristique.
Le choix de 15 % est post hoc et n'est pas une borne statistique de durée.
La marge est déjà exprimable en réduisant le délai fourni à Topology. Il reste
à mesurer une politique de calibration des durées sous charge et sur missions
réelles. Les résultats ne mesurent ni un coût monétaire ni une performance de
modèles IA. Le script reproductible est `research/program/topology_local_t90.py`;
les deux résultats bruts incluent les modèles, plans, durées par tâche et
répétitions, dans `research/program/results/topology-local-t90*.json`.
