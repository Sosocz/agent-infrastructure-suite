# Amortissement de Topology — analyse secondaire

Utiliser sans nouvelle exécution les 20 paires T72 de operations.json. Mesure : différence de temps total classique moins AIS, en incluant le solveur payé une fois par plan. Grille fixée avant le calcul : réutilisations 1, 10, 100 ; vitesse d'exécution relative 1, 10, 100. Un facteur divise les deux temps d'exécution et laisse les coûts de planification mesurés inchangés. Conserver cold start et valeurs atypiques. Rapporter médiane des différences appariées, nombre de gains et somme des temps. Une observation d'exécution par plan rend la projection exploratoire. Les durées de calcul, les demandes et les contraintes doivent rester stables pendant toute réutilisation. Aucun prix ni nouvel agent.

| Réutilisations | Vitesse | Gains / 20 | Gain médian (ms) | Gain cumulé (ms) |
|---:|---:|---:|---:|---:|
| 1 | 1 | 0 | -2.373 | -356.536 |
| 1 | 10 | 0 | -2.348 | -355.358 |
| 1 | 100 | 0 | -2.345 | -355.240 |
| 10 | 1 | 1 | -2.327 | -368.309 |
| 10 | 10 | 0 | -2.373 | -356.536 |
| 10 | 100 | 0 | -2.348 | -355.358 |
| 100 | 1 | 7 | -3.920 | -486.047 |
| 100 | 10 | 1 | -2.327 | -368.309 |
| 100 | 100 | 0 | -2.373 | -356.536 |

Pour une exécution à vitesse observée, le choix exact a coûté davantage de temps total dans chacune des 20 paires. Pour cent réutilisations à vitesse inchangée, sept gains projetés ; la médiane reste défavorable. Une amélioration du coût déclaré du plan peut avoir une valeur indépendante de cette latence. L’échantillon ne mesure aucune recette financière. Reproduction : python -m research.commercial.topology_amortization.
