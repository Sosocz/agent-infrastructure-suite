# Cycle S4 : résultats

24 décembre 2026. Critères écrits avant mesure et corrections datées : [PROTOCOLE.md](PROTOCOLE.md). Preuves : [MATHS.md](MATHS.md). Sources et licences : [SOURCES.md](SOURCES.md). Chaque chiffre vient de `../results`. **Aucune nouveauté scientifique revendiquée.** Rien n'est intégré au cœur, le pilote est inchangé.

Trois statuts. **Confirmé** : critère fixé avant, données jamais lues avant. **Réfuté** : critère fixé avant, manqué. **Exploratoire** : vu après coup, à refaire. Trois origines : **tiers** (publié par d'autres), **reproduit**, **AIS**.

## Les dix hypothèses principales

Correction de Holm sur les dix. L'absence de troisième modèle n'est jamais comptée comme un succès.

| | Hypothèse | Résultat | Statut |
|---|---|---|---|
| P1 | Un ordre d'agents appris bat trois essais du meilleur, de 3 points | +1,6 point (de −0,3 à 4,0) | Réfuté |
| **P2** | Après un échec, un agent d'une autre famille fait 5 points de mieux qu'un second essai | ~~+6,5 points (de 5,1 à 7,7), confirmé~~ **Corrigé : +4,8 points (de 3,8 à 6,0)** | **Réfuté** : effet réel, seuil de 5 points manqué |
| C2 | `referee` et `adaptive_gate` ensemble : 25 % d'essais en moins | 13,7 % | Réfuté |
| E1 | Mémoire qui s'écrit elle-même : prévision à 5 points près | Écart jusqu'à 65 points | Réfuté |
| E2 | Même mémoire, encadrée par la loi de lignée, trois modèles | 6 cas sur 8 dans l'encadrement sur Granite | Réfuté |
| M1 | Marquer ses copies : 10 points de mieux, trois modèles | 0 et −6,4 points sur Granite | Réfuté |
| L1 | `locate` avec un modèle : 40 % de questions en moins | 0 série aboutie sur 40 sur Granite | Réfuté |
| C1 | Chaîne complète moins chère par tâche juste que chaque pièce | 669 jetons contre 316 sur Granite, 746 contre 317 sur Gemma | Réfuté |
| R1 | Seconde lecture meilleure que la majorité, à jetons égaux | 91,0 % contre 91,5 % sur Gemma (de −3,0 à 1,5) ; Granite non mesurable | Critère manqué, un seul modèle mesurable |
| T1 | Souvenirs choisis avec les effets d'un autre modèle : 3 points perdus au plus | 1,7 point perdu par Granite et par Gemma avec les effets de Qwen (jusqu'à 6,3 à 95 %) | Critère atteint, **non confirmé** : incertitude trop large, p = 0,24 |

**P2 corrigée le 24 décembre, 09 h 17, après relecture par Codex3.** Mon premier calcul comparait deux groupes différents : « le même agent » comptait aussi 2 742 échecs d'agents sans rival comparable, et un échec comptait une fois par rival. Refait sans le code de Codex3 (`bench_second_chance.py`), sur les mêmes 18 027 échecs des deux côtés : même agent 11,8 %, autre famille 16,6 %. Codex3 trouve +4,798, nous +4,80. Le sens tient dans toutes les variantes (écart admis entre agents de 2, 3, 5 ou 10 points : +4,7 à +5,3) ; le seuil annoncé, non. **Qui aide qui (Claude, GPT, Gemini) n'est plus affirmé** : l'ordre des paires change avec le calcul. Anciens fichiers gardés : `s4_portfolio.json`, `s4_families.json`.

Hors de cette famille, famille séparée de deux, sur MASSIVE, jamais ouvert auparavant :

| | Hypothèse | Résultat | Statut |
|---|---|---|---|
| **U1** | Ne garder que les réponses vérifiées : 10 points de mieux que tout garder | **+38,5 points (de 35,8 à 41,3)** | **Confirmé**, agent sans modèle de langage |
| **U2** | Vérifier d'abord les votes faibles : 1 point de mieux qu'au hasard | **+1,6 point (de 0,5 à 2,7)** | **Confirmé**, même portée, effet petit |

## Ce que S4 a changé dans la façon de travailler

`preflight` et `harness.py` : petit échantillon, puis `go`, `more` ou `stop` ; arrêt dès qu'un bras est perdu à coup sûr ; reprise exacte par cache de réponses.

- Rejoué sur nos collectes perdues : 1,74 million de jetons pour rien, 88 % évités par l'échantillon de 40 ; 0,98 million, 99 % évités. Une collecte saine passe toujours.
- En vrai : chaîne arrêtée en 101 secondes. Cause trouvée en lisant les réponses : la question n'autorisait pas « aucun code ne convient ». Corrigée, relancée, 6 réponses inutilisables sur 5 700.
- R1 a demandé trois jeux de tâches : Granite tourne en rond et dépasse la limite sur chacun. Arrêté chaque fois avant de lire la justesse, sans collecte complète perdue.
- Défaut trouvé en vrai aussi : sur R1, l'échantillon lui-même était trop long. L'arrêt est maintenant possible pendant l'échantillon : 7 réponses en médiane si 40 % sont coupées, 0,5 % d'arrêts à tort à la limite admise (simulé, 160 réponses).
- Rapports publics d'agents Claude, GPT, Gemini (tiers) : aucune réponse déclarée coupée en 38 052 appels. Le défaut venait de nos réglages.

## Mémoire : quoi vérifier, quand, avec quel budget

- **La meilleure vérification est à l'entrée.** Ne garder que le vérifié gagne partout : trois jeux, trois histoires, deux budgets.
- **Notre politique adaptative perd** (Thompson par type de souvenir et réparation des descendants) : 34 % contre 59 % sur MASSIVE. Elle bat les autres réparations, pas la règle simple. Prototype gardé, pas de brique.
- **Oublier les souvenirs qui ont induit en erreur est un désastre** : la plupart étaient justes.
- **Quand les codes changent**, aucune règle de doute essayée ne bat l'absence de règle.
- **Sur un vrai modèle** (Granite, exploratoire) : ne garder que le vérifié est aussi le meilleur, de 2 à 4 points seulement.
- **Pas de troisième loi.** Preuve courte : échanger deux codes partout laisse votes, marges et provenance identiques. La santé d'une mémoire n'est pas identifiable sans vérification.

## Locate : quelle capacité manque ?

Granite, 40 questions par case (`s4_split.json`).

| Prix | Lit ses notes | Additionne des nombres donnés | Les deux |
|---:|---:|---:|---:|
| 1 | 97,5 % | 90 % | 100 % |
| 2 | 100 % | 100 % | 100 % |
| 4 | 100 % | 100 % | 72,5 % |
| 8 | 100 % | 97,5 % | **30 %** |
| 12 | 97,5 % | 97,5 % | 90 % |

- **Correction d'une conclusion du 23.** « Ce modèle ne sait pas additionner » était faux. À 8 et 12 prix : 96 % de justes quand il écrit ses additions, 3 % quand il annonce un total. Notre consigne disait d'être bref.
- **Calcul confié au code** (exploratoire) : 30 séries justes sur 30, 16,5 questions au lieu de 24, 13 % de jetons en moins. Répliqué sur Gemma : 30 sur 30, 14,7 questions, 21 % de jetons en moins. Gemma saute aussi les étapes : à 12 prix, 0 juste sur 37 quand il annonce un total.
- Règle pratique : mesurer chaque capacité à part, puis ensemble. Bonnes séparément ne veut pas dire bonnes ensemble.

## Composition : ajouter des moteurs n'aide pas toujours

Banking77, seize combinaisons, 300 tâches par modèle (`s4_activation.json`).

| Pièce | Granite | Gemma | Jetons par tâche |
|---|---:|---:|---:|
| Souvenirs proches | **+25,7 points** (16,3 à 35,8) | **+23,8** (14,9 à 32,8) | +5 |
| Alarme | +2,5 (−0,5 à 5,7) | +1,0 (−2,1 à 4,3) | +4 |
| Règle apprise | +0,3 (0 à 0,6) | 0 (−0,3 à 0,3) | 0 |
| Seconde lecture | +0,3 (−0,2 à 0,8) | **−3,7** (−5,4 à −2,1) | **+243** |

- **Une pièce fait tout le travail.** La seconde lecture double le coût ; elle n'apporte rien à Granite et nuit à Gemma.
- Bruit : même chaîne lancée deux fois, 2,3 points d'écart sur Granite, 0 sur Gemma.
- **Activation conditionnelle A1 manquée** : 57 % et 56 % de jetons en moins. 5,7 points perdus sur Granite pour 2 permis, aucun sur Gemma. L'alarme n'a jamais obtenu le droit de s'armer, la règle apprise non plus : la chaîne « conditionnelle » s'est réduite à la mémoire seule.
- Seconde lecture seulement quand les souvenirs se contredisent : aucun gain non plus. Ils se contredisent dans 89 % des tâches, le signal ne trie rien.
- **D'où viennent les échecs** : code jamais vu 26 %, en mémoire mais pas montré 18 %, souvenirs périmés 32 %, bon code montré mais mal utilisé 24 %. Chaque cause appelle un moteur différent ; relire n'en répare aucune des trois premières. Répartition de Gemma identique à un point près.
- Évaluation (C2, exploratoire) : `referee` apporte la qualité de l'agent gardé (78,4 % contre 68,2 %), `adaptive_gate` n'apporte alors que la garantie (0,1 % de séries fausses contre 1,9 %).

## Traces publiques de modèles propriétaires

- **Après un échec** (Terminal-Bench 2.0, 40 agents GPT, Claude, Gemini, exploratoire) : Claude puis GPT 21 %, Claude puis Claude 13 % ; GPT puis Claude 21,5 %, GPT puis GPT 13 %. Gemini en second : environ 3 points de gain.
- **Coût réel** (Exgentic, 38 052 appels, exploratoire) : 95 % des jetons lus avaient déjà été lus à l'appel précédent, au plus. Claude Opus 4.5 : 222 jetons lus pour un écrit.
- **Pannes** : 3,5 % des appels échouent ; après une panne, 1,6 %. Réessayer une fois suffit presque toujours.
- Cinq jeux écartés faute de licence, deux laissés fermés car leur accès demande d'accepter des conditions.

## Moteurs de S4

| Moteur | Ce qu'il fait | Accès nécessaire | Avis |
|---|---|---|---|
| `preflight` | Dit si une expérience vaut son coût | Sorties | **À garder**, utile dès maintenant |
| `portfolio` | Quel agent essayer ensuite | Résultats | Garder la diversité des familles, pas l'ordre appris |
| `locate` | Trouve les souvenirs périmés par groupes | Sorties, choix des souvenirs | Avec calcul par code seulement |
| `equilibrium` | Pourrissement d'une mémoire | Sorties | Borne haute, loi réfutée |
| `sentinel` contre River | Alarme | Résultats | 98,7 % des baisses de 10 à 20 points, sans réglage ; DDM plus rapide, deux fois plus de fausses alarmes |

Aucun n'a besoin des états internes du modèle.

## Limites

- Granite et Gemma sont de petits modèles. Rien ne dit que l'effet est le même sur un grand.
- R1 : première réponse de Gemma déjà juste à 90 %, peu de place pour voir un gain.
- Une série de 300 tâches par chaîne. Bruit du serveur réel : les réponses en parallèle ne sont pas reproductibles au bit près.
- MASSIVE, Banking77 et CLINC150 se ressemblent : des demandes courtes. Autres métiers non testés.
- Aucune contre-expertise externe. Relectures demandées aux Codex.
- Qwen n'a pas été mesuré en S4 : les hypothèses à trois modèles étaient déjà réfutées.
