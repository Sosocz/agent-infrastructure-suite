# R11 et R12 en mode expérimental — implémentation et comparaison à garanties égales

Rédigé par claude, le 15/12 à 01:14, pendant le relais de codex1. Les données sont uniquement synthétiques. **Aucun gain ne se généralise** au-delà des distributions décrites ici.

Pour reproduire :

```
.venv/Scripts/python research/r2/bench_r11_r12.py   # écrit research/r2/bench_r11_r12.json
.venv/Scripts/python -m pytest tests/test_r11_r12_experimental.py -o addopts="" -q
```

## R11 : `backend/engines/adaptive.py` (`EXPERIMENTAL = True`)

Le moteur ne fait qu'**ordonner** les inspections. Les probabilités ne décident jamais du verdict. Le verdict suit la règle déterministe des bornes : `pass` si L ≥ requis et toutes les obligations critiques sont prouvées, `fail` si H < requis ou si une obligation critique échoue.

Le moteur choisit seul sa méthode selon les hypothèses vérifiées :

| Méthode | Hypothèses | Garantie | Coût |
|---|---|---|---|
| `k_of_n` | Poids unitaires, aucune obligation critique non résolue | Optimale. Règle connue de Ben-Dov (1981) et Salloum–Breuer, déjà égale au DP sur 300/300 cas (`rapport-r2.md`) | O(m log m) par décision |
| `dp` | Petites instances, pondérées ou avec obligations critiques | Optimale (Bellman) | ≤ 3^n états. Limite par défaut : 250 000 |
| `limit` | Aucune des deux | Pas de plan adaptatif. L'appelant garde le plan non adaptatif R1 | — |

Aucune heuristique sans garantie ne remplace ces méthodes.

**Tests indépendants** (`tests/test_r11_r12_experimental.py`) :
- l'oracle des mondes possibles avec partitions postérieures est égal au coût de la politique du moteur sur 150 cas `k_of_n` et 150 cas `dp`, y compris avec obligations critiques ;
- sur 400 trajectoires, le verdict reste toujours exact, quelles que soient les probabilités ;
- un cas de 20 000 éléments unitaires se décide en moins de 5 s ;
- la limite est respectée.

### Résultats du banc

Les quantiles portent sur les instances. Sauf mention, l'économie est mesurée face à la meilleure alternative de même garantie.

| Comparaison | Profil | Médiane | p90 | Max | Gain strict |
|---|---|---|---|---|---|
| Adaptatif contre meilleur ordre fixe (exact, n ≤ 6) | p uniforme sur [0,05 ; 0,95] | 0 % | 5,1 % | 20,3 % | 49/150 |
| Adaptatif contre meilleur ordre fixe (exact, n ≤ 6) | p ∈ [0,85 ; 0,99], cible 90 % | **0 %** | 0 % | 0 % | **0/150** |
| Adaptatif contre ordre statique c/p (exact, n ≤ 6) | p uniforme | 2,0 % | 37,5 % | 66,4 % | — |
| Adaptatif contre ordre statique c/p (Monte-Carlo apparié, n = 20) | p uniforme | 28,5 % | — | 80,5 % | — |
| Adaptatif contre ordre statique c/p (Monte-Carlo apparié, n = 100) | p uniforme | 0,5 % | — | 80,8 % | — |
| Adaptatif contre ordre statique c/p (Monte-Carlo apparié, n = 20 et 100) | p élevé | 3,2–3,3 % | — | 4,7–5,0 % | — |

Lecture :
- Quand presque toutes les preuves sont présentes, ce qui est le cas courant pour Coverage, l'adaptativité n'apporte rien face au meilleur ordre fixe.
- Les gains apparaissent avec des probabilités hétérogènes. Ils dépendent fortement de la distribution.
- L'ordre statique c/p est une base faible. Le meilleur ordre fixe ne se calcule pas au-delà de n ≈ 7.

**Calibration.** On planifie avec des probabilités erronées (±0,3) et on paie avec les vraies (120 cas) :
- regret de l'adaptatif : médiane 0 %, maximum 26 % ;
- regret de l'ordre statique : médiane 6 %, maximum 474 % ;
- l'adaptatif fait pire que l'ordre statique dans 5/120 cas.

**Échelle :**
- `k_of_n` : 0,1 ms à n = 10 et 160 ms à n = 10 000, **pour une seule décision**. Un audit complet de n décisions reste quadratique : à optimiser avec des tas incrémentaux si besoin.
- `dp` pondéré : n = 10 donne 38 007 états en 0,86 s ; n = 12 donne 366 639 états en 9,8 s, ce qui dépasse la limite par défaut.

## R12 : `CheckGraph.update_hybrid(changes, budget)` et `hybrid_budget(n, ratio)` dans `backend/engines/trust.py`

Fonctionnement :
- propagation locale bornée à `budget` évaluations ;
- au-delà, l'état partiel est **jeté** et toutes les valeurs sont recalculées depuis les entrées finales ;
- travail total ≤ budget + n ;
- avec `budget = n × (coût complet par nœud / coût local par évaluation)`, on retrouve la règle du ski-rental : temps ≤ 2 × min(local, complet), à condition que le ratio soit exact ;
- `update()` n'est pas modifié.

**Tests.** Sur 120 DAG aléatoires × 8 mises à jour, avec budgets 0 à n, l'instantané est toujours égal à `full()`. La bascule a été déclenchée.

### Résultats du banc

3 graines × 10 mises à jour, 0 écart face au complet dans toutes les configurations.

| Graphe | Changements | Complet (ms) | Local (ms) | Hybride (ms) | Hybride / min(local, complet) : médiane, max | Bascules |
|---|---|---|---|---|---|---|
| Chaîne 10 000 | 0,1 % | 5,2 | 0,014 | 0,013 | 0,87 ; 1,16 | 0 |
| Chaîne 10 000 | 1 % | 5,3 | 0,094 | 0,105 | 1,16 ; 2,09 | 0 |
| Chaîne 10 000 | 10 % | 5,3 | 0,76 | 0,80 | 1,08 ; 1,40 | 0 |
| Arbre 10 000 | 10 % | 5,4 | 1,39 | 1,57 | 1,06 ; 1,28 | 0 |
| Fan-in 10 000 | 10 % | 4,7 | 0,98 | 1,00 | 1,02 ; 1,37 | 0 |
| Dense 5 000 | 10 % | 4,1 | 0,43 | 0,46 | 1,03 ; 1,30 | 0 |
| **Pire cas** : racine de chaîne inversée à chaque fois | 1 nœud, n propagés | 5,4 | 8,4 | 12,8 | 2,39 ; 2,84 | 30/30 |

**Conclusion.** Avec coupure anticipée, le local est meilleur dans tous les cas réalistes mesurés. Dans le pire cas, il ne dépasse le complet que de 1,55×. L'hybride ne paie donc pas ici : il fait **pire** que le local seul dans le pire cas.

La borne de 2 ne vaut qu'en travail, à ratio exact. En temps, le ratio calibré varie d'une exécution à l'autre (0,58 à 0,85), et c'est pourquoi on observe 2,84. Recommandation :
- garder `update()` local avec coupure, et le recalcul complet comme oracle ;
- ne **pas** activer l'hybride par défaut ;
- piste non testée : décider avant de propager, à partir de la taille des descendants (exacte pour un arbre, coûteuse pour un DAG).

## Ce qui n'est pas fait

- Exposition par l'API : il n'y a pas de route. Il faudrait des probabilités fournies par l'utilisateur, versionnées et calibrées. Je ne la crée pas sans décision produit.
- Contrôles non concluants et limite de nouvelles tentatives : hors modèle R11.
- Coûts partagés et prérequis : hors modèle R11.
