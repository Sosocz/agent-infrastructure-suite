# Audit — coûts conditionnels

400 paires sur dix cellules, 40 par cellule. Chaque ligne donne les lectures moyennes et les erreurs observées. Gain = temps classique moins AIS, en ms par décision. Colonnes de gain pour quatre durées hypothétiques par lecture ; temps moteur individuel mesuré sur Windows.

| N | Défauts | Lectures AIS / classique | Faux accords AIS / classique | Gain 0 ms | Gain 0,1 ms | Gain 1 ms | Gain 10 ms |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 100 | 0 | 44.00 / 23.00 | 0 / 0 | -0.32 | -2.42 | -21.32 | -210.32 |
| 100 | 9 | 97.83 / 91.08 | 0 / 0 | -0.73 | -1.41 | -7.48 | -68.23 |
| 100 | 10 | 99.95 / 90.33 | 0 / 0 | -0.78 | -1.74 | -10.40 | -97.03 |
| 100 | 11 | 93.80 / 91.90 | 0 / 1 | -0.69 | -0.88 | -2.59 | -19.69 |
| 100 | 20 | 56.20 / 56.20 | 0 / 0 | -0.42 | -0.42 | -0.42 | -0.42 |
| 300 | 0 | 59.00 / 27.00 | 0 / 0 | -0.49 | -3.69 | -32.49 | -320.49 |
| 300 | 29 | 298.45 / 291.80 | 0 / 0 | -3.12 | -3.79 | -9.77 | -69.62 |
| 300 | 30 | 299.73 / 286.20 | 0 / 0 | -3.14 | -4.49 | -16.66 | -138.39 |
| 300 | 31 | 289.32 / 289.32 | 0 / 0 | -3.05 | -3.05 | -3.05 | -3.05 |
| 300 | 60 | 150.00 / 150.00 | 0 / 0 | -1.57 | -1.57 | -1.57 | -1.57 |

Aucun faux rejet. Les seules acceptations statistiques anticipées du témoin ont lieu au regard préfixé. La probabilité de sa région sous le premier lot inacceptable est au plus 5 % par construction ; les arrêts arithmétiques ne peuvent ajouter de fausse acceptation. Les deux garanties supposent une permutation uniforme et des verdicts fidèles. Un lot accepté à tort reste possible.

Les deux plans classiques (taille, seuil) sont N=100 (23, 0), N=300 (27, 0). Leur coût de conception mesuré est respectivement 3.2 ms, 67.5 ms. Il est amortissable entre lots et exclu des colonnes. Aucune conversion monétaire. Une lecture plus rapide réduit mécaniquement la valeur des lectures évitées.

Reproduction : python -m research.commercial.audit-cost.run depuis la racine avec le Python AIS existant. Les durées varient ; le plan, les étiquettes, les ordres et les décisions sont déterministes. Résultats bruts dans results.json.

## Comparaison à risque contrôlé

Le risque nominal de 5 % masque une différence. Sur 100 éléments dont 11 défectueux, le risque exact de faux accord est 0,354 % pour le PPR et 4,718 % pour le premier témoin. Le PPR coûte en moyenne 3,26 lectures supplémentaires. Sur cette seule population et hors surcoût moteur, il devient préférable si un faux accord coûte plus de 74,73 lectures. Ce seuil est conditionnel au mélange et au témoin.

Témoin renforcé : recalibrer son regard fixe avec pour plafond le risque réel du PPR au premier lot inacceptable. Les différences ci-dessous valent AIS moins témoin ; risque en points de pourcentage. Une différence positive de lectures indique davantage de travail pour AIS.

| N | Défauts | Regard classique | Lectures moyennes supplémentaires AIS | Différence de risque (points) |
|---:|---:|---:|---:|---:|
| 100 | 0 | 39 | 5.000 | 0.00000 |
| 100 | 9 | 39 | -0.440 | 0.00000 |
| 100 | 10 | 39 | -0.015 | 0.00000 |
| 100 | 11 | 39 | 0.056 | 0.05880 |
| 100 | 20 | 39 | 0.000 | -0.00101 |
| 300 | 0 | 46 | 13.000 | 0.00000 |
| 300 | 29 | 46 | -0.303 | 0.00000 |
| 300 | 30 | 46 | 0.281 | 0.00000 |
| 300 | 31 | 46 | 0.440 | 0.00521 |
| 300 | 60 | 46 | 0.002 | -0.00128 |

La loi exacte compte les ordres binaires possibles, avec arrêt aux préfixes terminaux. La somme des masses est contrôlée pour chaque population et chaque bras. Les coûts des lectures sont supposés constants. Les probabilités de défaut des missions futures restent inconnues.

Commandes complémentaires : python -m research.commercial.audit-cost.exact puis python -m research.commercial.audit-cost.matched. Les fractions complètes figurent dans exact-result.json et matched-result.json.
