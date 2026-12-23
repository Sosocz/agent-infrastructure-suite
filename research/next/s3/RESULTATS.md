# Cycle S3 : résultats

23 décembre 2026. Critères dans [PROTOCOLE.md](PROTOCOLE.md), énoncés et preuves dans [MATHS.md](MATHS.md). Graine de validation 730017. Chaque chiffre vient de `../results`. **Aucune nouveauté scientifique revendiquée.** Rien n'est intégré au cœur.

Modèle local : Qwen4-35B-A3B, version GSQ-RCO-IQ3_S déjà installée, modifiée par un tiers. Les conclusions portent sur cette version et sur des tâches inventées.

## Vue d'ensemble

| Sujet | Critère | Résultat | Avis |
|---|---|---|---|
| Familles de compression du cache KV, à octets égaux | Coût au plus 10 % au-dessus de la meilleure famille | **Manqué** dans 3 cas sur 4 | Fixer une famille d'avance |
| Repli sur le cache complet | 15 % d'octets lus en moins | Tenu pour une promesse de 5 % (38,5 % contre 52,7 %), pas pour 10 % ni 20 % | Utile aux promesses strictes |
| Types de cache, grand modèle | Même ordre que le petit | **Non concluant** : bruit du serveur trop fort | Refaire avec plus de fichiers |
| `referee`, comparaison sur un lot | 10 points de mieux que `settle` | Tenu : 53,3 % d'essais économisés contre 19,7 %, verdict faux 0,07 % | **Pas nouveau** : BranchCert |
| `referee` avec historique | 3 points de plus | **Manqué** : 2 points | Leur prédicteur fait mieux |
| Plafond des votes (`horizon`) | Couverture 95 %, mesure dans l'intervalle | Tenu, 6 groupes sur 6 | Intervalle large |
| `credit`, effet d'un souvenir | Classement au moins égal au retrait un par un | Tenu : 92 % contre 69 %, aucun verdict faux, 13 effets sur 13 confirmés par rejeu | **À poursuivre** |
| Gain fois besoin | 2 points au-dessus de chaque terme seul | Tenu : 78,3 %, contre 71,8 % et 40,3 %. Confirmé sur 600 réponses neuves : 81,8 %, contre 72,1 % et 39,2 % | Dépassé par la ligne suivante |
| Comparer des ensembles de souvenirs | 2 points au-dessus de gain fois besoin, sur réponses neuves | Tenu : 86,9 %, pour 87,7 % au mieux après coup | **À poursuivre**, intégré à `credit` |
| `sentinel`, alarme | Délai moyen avant fausse alarme au moins A | Tenu : 918 pour 500 demandés | Lent sur les petites dérives, utile en vrai |
| `forget`, oubli certifié | Aucune réponse changée ; épreuve réelle | Tenu : 11 400 réponses, 8 épisodes gardés sur 200. **Un critère réel manqué** | Une seule famille de règles |
| `evidence`, preuve entre organisations | Au plus 5 % de fausses preuves | Tenu : 0,7 %, contre 12,6 % pour le test habituel | **À poursuivre** |
| Doute déclaré contre votes | Gain d'au moins 0,01 pour réfuter | Gain −0,003, de −0,007 à 0,002 : le doute déclaré n'ajoute rien ici | Ne pas payer ce module |
| Seconde réflexion | Gain net au-dessus de 3 points, intervalle positif | Tenu : 16 corrigées, 4 gâchées sur 160, +7,5 points, de 1,9 à 12,5 | **À poursuivre** : une relecture vaut cinq votes |
| Couper le raisonnement | 20 % de jetons économisés, 10 % de perte | **Manqué** : 4 % | Sans intérêt pour ce modèle |
| Adaptive Gate contre REUSE | Exploratoire | 2,9 vraies promotions contre 1,9, l'inverse quand les bons candidats sont rares | À confirmer par un autre agent |

## Mémoire sous changement de règle, modèle local (E2b et I)

400 tâches, 4 flux, règle inversée après 50 (`s3_windows.json`).

| Mémoire | Avant | Après | Jetons par tâche |
|---|---|---|---|
| 10 derniers épisodes | 60,5 % | 54,5 % | 319 |
| 30 derniers épisodes | 71,5 % | 33 % | 744 |
| 30, vidée à l'alarme de `sentinel` | **77,5 %** | 53 % | 650 |
| Épisodes gardés par `forget` | 65 % | **56,5 %** | **250** |

- `sentinel` : critère tenu. Changement vu 5 à 18 tâches après, dans les 4 flux ; une alarme avant tout changement. Face à la fenêtre de 10, gain moyen de 7,8 points, intervalle de 0 à 14,8 : non concluant.
- `forget` : **critère manqué** avant l'inversion (65 % contre 71,5 % pour 30 épisodes). Tenu après, et avec trois fois moins de jetons. Ce qui suffit à un raisonneur parfait n'est pas ce qui aide le plus ce modèle.

## Budget de raisonnement (D)

120 questions, raisonnement activé (`s3_reason.json`).

- Réflexion complète : 120 réponses justes sur 120, 192 jetons en moyenne.
- Répéter ou réfléchir (D2, 60 mêmes questions) : une réflexion, 100 % pour 193 jetons ; majorité de trois réponses directes, 86,7 % pour 325 jetons ; une réponse directe, 84,4 % pour 109 jetons. Écart de 13,3 points, intervalle de 5 à 21,7. **Réfléchir une fois l'emporte**, règle tenue.
- Correction : une version précédente de ce bilan annonçait 29 % pour le vote. Chiffre faux, dû à des réponses coupées à 40 jetons.
- **Critère manqué** : 4 % de jetons économisés à perte certifiée de 10 %, pour 20 % visés. À 5 %, 1,5 %. Ce modèle s'arrête déjà de lui-même.
- Les sondes coûtent plus qu'elles n'économisent : trois réponses concordantes, 9 % de jetons en plus.

## Doute déclaré et seconde réflexion (G et K)

160 questions, cinq réponses directes, 400 jetons au plus (`s3_doubt.json`).

- Une réponse : 86,3 %. Relue : 93,8 %. Majorité de cinq : 93,8 %. La relecture fait donc aussi bien en deux appels.
- Doute déclaré : aucun apport une fois les votes connus. Puissance faible, dix erreurs seulement.
- **Correction.** Première collecte jetée, réponses coupées à 40 jetons : elle annonçait la relecture « non concluante ». Conclusion inversée par des données propres. 57 réponses sur 960 atteignent encore la limite.

## Types de cache sur grand modèle (A3)

60 fichiers réels de 2 049 jetons, une question à réponse vérifiable (`s3_cache_large.json`).

| Cache | Réponses justes | Réponses changées face à f16 |
|---|---|---|
| f16 | 71,7 % | |
| f16, relancé | 70 % | 11,7 % |
| q8_0 | 75 % | 8,3 % |
| q5_0 | 71,7 % | 13,3 % |
| q4_0 | 68,3 % | 18,3 % |

**Non concluant** : le bruit du serveur, 11,7 %, couvre presque tous les écarts. Aucun gain de temps. L'ordre du petit modèle n'est ni confirmé ni infirmé. Leçon de méthode : sans témoin répété, on aurait attribué 12 % de changements à la compression.

## Ce qui a changé d'avis en route

- **Priorité perdue.** Trois méthodes que nous pensions peu couvertes ont une antériorité directe, trouvée après mesure : certification du cache ([2609.27981](https://arxiv.org/abs/2609.27981)), contrôle des promotions ([PACE](https://arxiv.org/abs/2606.08106), [REUSE](https://arxiv.org/abs/2609.33180)), arbitre sur lot fini ([BranchCert](https://arxiv.org/abs/2611.41181), publié le 18 décembre). Chercher plus longtemps avant de coder.
- **Mémoire.** Les leçons rédigées perdent contre les épisodes bruts. Le travail utile est de savoir lesquels montrer (`credit`), lesquels effacer (`forget`) et quand tout est périmé (`sentinel`).
- **Preuve portable.** Notre première fusion, prudente, perd beaucoup de puissance quand des tâches sont communes (47,5 % de vraies améliorations démontrées contre 76,4 %). Écarter les tâches déjà vues rend toute la puissance (76,6 %). Ce remède a été trouvé après la première lecture : exploratoire.

- **Trois collectes défectueuses le même jour**, toutes sur la lecture des réponses, pas sur la statistique : fin de réflexion perdue, réponses coupées à 12 puis à 40 jetons. Règle adoptée : compter les réponses coupées, et relire des réponses brutes avant tout calcul.

## Une infrastructure commune d'évaluation

Les moteurs s'emboîtent par leurs données, sans dépendre les uns des autres :

1. `settle` puis `referee` : choisir une version avec le moins d'essais possible.
2. `adaptive_gate` : garder la garantie quand le même banc sert des centaines de fois.
3. `frontier` : fixer le réglage le moins cher qui tient une promesse.
4. `evidence` : transmettre la preuve obtenue, voir [RECU-DE-PREUVE.md](RECU-DE-PREUVE.md).
5. `sentinel` : surveiller en service, et rouvrir l'évaluation à l'alarme.
6. `credit` : apprendre de l'usage quels souvenirs garder.

Les risques s'additionnent : une chaîne de trois étapes à 5 % promet 15 %, pas 5 %. La chaîne complète n'a pas été mesurée d'un seul tenant.
