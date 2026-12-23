# Bilan de vérification du 14 décembre 2026

Les deux SDK exécutent une mission de facturation synthétique sur FastAPI et PostgreSQL dans la même organisation de test. Chaque client crée sa propre mission. Ils retrouvent exactement [les identifiants attendus](invoices.json), de invoice-090 à invoice-099. Sur 100 déclarations, 90 sont attestées. Le contrat exige 100 %, son verdict est négatif. Trois tentatives coûtent 34 200 000 micro-euros. Le second envoi est reconnu comme doublon après clôture. La relecture confirme les deux décisions.

## Résultats des mesures

[Mesures brutes](../benchmarks/integration-v1.json) · [générateur des cas](../datasets/workloads.py) · [protocole](../benchmarks/run.py)

Windows AMD64, Python 3.13.14, moteurs 1.0.0. Tailles 100, 1 000, 10 000, avec 21 répétitions par taille et par implémentation. Chaque cas comporte une empreinte de ses données. Le protocole compare le résultat à une référence avant le chronométrage et à chaque répétition. Il alterne l’ordre d’exécution, mesure le temps avec perf_counter_ns et collecte le pic d’allocations Python séparément via tracemalloc. Le tableau donne les mesures pour la taille 10 000. Les temps sont en millisecondes.

| Cas | Médiane moteur | 95e centile | Médiane référence | Pic Python en Kio |
|---|---:|---:|---:|---:|
| contract | 42,715 | 43,921 | 9,422 | 3 |
| coverage | 10,711 | 11,589 | 1,410 | 1153 |
| datasets | 15,464 | 15,780 | 15,766 | 2 |
| economics | 17,160 | 18,100 | 1,280 | 2084 |
| experiments | 7,605 | 7,718 | 0,334 | 117 |
| failures | 13,182 | 13,690 | 3,458 | 5 |
| knowledge | 18,995 | 19,537 | 0,472 | 1 |
| transfers | 16,877 | 19,664 | 19,330 | 2916 |
| trust | 1,625 | 1,766 | 0,099 | 45 |

La taille désigne des obligations pour Coverage, des décisions pour Contract, des identifiants de dépenses pour Economics, des dossiers pour FailureBank, des blocs de 64 octets pour Passport, des tâches pour Transfer, des paires numériques pour Vault, des âges pour Expiration et des contrôles pour Trust. Le pic exclut les données déjà construites.

Les références contrôlent une sortie précise. Par exemple, la référence Economics somme les montants facturés uniques sur un jeu où chaque dépense a une facture. Le moteur vérifie aussi la cohérence des tentatives et construit les ventilations. L’écart mesuré justifie de profiler ces opérations avant d’ajouter un cache. Les temps ne caractérisent ni les requêtes HTTP, ni PostgreSQL, ni une charge multi-utilisateur. Les petites différences de médiane ne suffisent pas à établir un avantage.

## Profil expérimental de confiance

Les huit contrôles obligatoires admettent trois états. Sur les 6 561 vecteurs énumérés, 6 305 produisent un refus, 255 restent indéterminés et un seul est accepté. Ce sont des comptes combinatoires, sans interprétation de fréquence réelle. Le profil de gravité écarte les notes informatives. Il refuse une politique sans contrôle obligatoire. Un contrôle absent est inconnu.

La moyenne illustrative du brief est 89,875 sur 100. Elle ne sert jamais de critère d’acceptation. Le prototype teste la logique de décision hors ligne. Les huit sorties ne sont pas encore reliées à une population de missions réelles étalonnée.

Pour un échec et 99 succès comparables, l’intervalle de Wilson à 95 % est environ [0,18 %, 5,45 %]. Une limite de 5 % reste indécidable. La moyenne bayésienne avec a priori uniforme vaut 2/102. Ces quantités répondent à des questions différentes. Sans total comparable, le moteur ne produit aucun risque. Les clients restent responsables de la cohérence de la période et du dénominateur déclaré.

## Reproduction depuis la racine

```powershell
uv run --frozen python -m research.integration.decision
uv run --frozen python -m research.benchmarks.run --sizes 100 1000 10000 --repeats 21 --output research/benchmarks/local-replay.json
```

La [recette HTTP](../../README.md) requiert une base de test. Les deux commandes ci-dessus n’en ont pas besoin. Les [arguments de correction](../algorithms/selection-api.md), les [preuves de l’équipe](../proofs/v1-preuves.md), les [limites](../limitations/v1-limites.md) et la [revue scientifique](../papers/etat-de-l-art.md) documentent les hypothèses.

## Limites de la livraison

- L’identité de la source est contrôlée par le rôle et la clé. Le journal et son empreinte résident dans la même base. Il n’existe pas encore de signature externe indépendante.
- Les déclarations de licence sont contrôlées syntaxiquement avec le référentiel SPDX disponible. Elles ne prouvent aucun droit de redistribution.
- Une reprise vérifiée compare les octets fournis aux empreintes annoncées. Sans ces octets, la liste réutilisable reste vide. La provenance du manifeste reste à établir.
- Le coffre compare les séries reçues, sans lancer un environnement d’exécution. Des empreintes d’entrée différentes bloquent la comparaison. Les essais stochastiques restent descriptifs.
- La validation locale ne démontre ni l’adéquation commerciale ni une aptitude à la production.
