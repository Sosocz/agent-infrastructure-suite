# Performances locales

3.13.14 (tags/v3.13.14:fd17997, Jun 10 2026, 13:03:48) [MSC v.1944 64 bit (AMD64)] · Windows-11-10.0.26300-SP0 · PostgreSQL 17 sous Docker Desktop.

Mesures brutes dans [before.json](before.json), [after.json](after.json) et [review-performance.json](review-performance.json). Après échauffement, 30 répétitions par cas, 500 transitions Verify et 12 résolutions Topology. Tracemalloc actif. CPU du processus Python sur la série, pic des allocations Python, taille JSON du dernier résultat, débit séquentiel. Les requêtes SQL excluent les échanges internes du pilote. Un échantillon de 12 ou 30 mesures place p99 au maximum observé.

| Cas | p50 avant ms | p50 après ms | p95 ms | p99 ms | SQL avant → après | appels/s | CPU ms | pic Kio | octets |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| sync1 | 8.4853 | 8.3616 | 9.3739 | 12.688 | 5.0 → 5 | 115.9 | 62.5 | 31.5 | 216 |
| sync8 | 28.0854 | 9.3242 | 11.851 | 11.919 | 26.0 → 5 | 103.9 | 109.4 | 57.7 | 650 |
| sync32 | 102.0194 | 14.204 | 15.739 | 16.511 | 98.0 → 5 | 69.9 | 187.5 | 166.3 | 2138 |
| verify | 0.0017 | 0.0017 | 0.0022 | 0.0032 | 0.0 → 0 | 557041.0 | 0.0 | 16.5 | 154 |
| transfer10 | 0.1235 | 0.1255 | 0.1477 | 0.1494 | 0.0 → 0 | 7807.0 | 0.0 | 7.6 | 50 |
| independence10 | 0.0579 | 0.0573 | 0.0656 | 0.078 | 0.0 → 0 | 17081.4 | 0.0 | 4.4 | 275 |
| transfer100 | 1.129 | 1.121 | 1.1926 | 1.3907 | 0.0 → 0 | 878.8 | 31.2 | 54.8 | 590 |
| independence100 | 0.4328 | 0.4281 | 0.5053 | 0.541 | 0.0 → 0 | 2290.6 | 15.6 | 23.8 | 1358 |
| transfer1000 | 12.8247 | 12.457 | 14.713 | 40.72 | 0.0 → 0 | 73.9 | 406.2 | 476.6 | 6890 |
| independence1000 | 4.342 | 4.3442 | 4.5835 | 5.0761 | 0.0 → 0 | 227.4 | 140.6 | 252.3 | 13961 |
| topology | 5.5731 | 5.5324 | 5.6375 | 5.6375 | 0.0 → 0 | 180.7 | 62.5 | 27.1 | 742 |
| verify_effect | — | 47.982 | 54.048 | 54.722 | — → 32 | 20.7 | 546.9 | 97.2 | 402 |

Sync mesure l’acquisition sur libellés neufs. Les requêtes incluent la configuration du tenant. Le passage de 3n+2 à 5 requêtes utilise insertion groupée, verrouillage ordonné, horloge serveur et mise à jour conditionnelle par lot. Sur 32 chemins, les deux séries après modification donnent 14,63 et 14,20 ms de médiane contre 102,02 avant. Sur un chemin, les médianes de 8,02 à 8,49 ms sont proches. Les petites différences hors Sync ne suffisent pas à établir une régression. La baseline historique du code ne peut être reconstruite exactement depuis Git, le dépôt partagé est sans premier commit.

Verify mesure séparément une transition en mémoire et cinq transactions avec signature factice. La réservation préventive a un coût propre. Les lignes Transfer couvrent la fermeture sur chaîne, Independence le packing sur ensembles disjoints et Topology six tâches. Les cas maximaux du solveur demandent une campagne spécifique.

## Contention réelle sur machine locale

Voir [contention.json](contention.json). Sur cinq courses par taille, un propriétaire par lot. Pour 2, 8 et 16 concurrents, médianes de 10,74, 18,36 et 35,35 ms. Ces latences incluent le pool et les verrous. Le temps de verrou isolé reste inconnu.

Deux threads mono-capacité exécutent des attentes temporisées de service synthétique. Sur dix essais, le plan CP-SAT dépasse réellement 40 ms deux fois et le plan heuristique quatre fois, hors temps de planification. La durée déclarée n’absorbe ni réveil tardif ni surcharge de l’hôte. Mesurer des durées applicatives avant tout engagement.

## Reproduction

Depuis la racine, environnement Python 3.13 verrouillé avec extras Topology et remote, PYTHONPATH incluant la racine et sdk/python. Définir DATABASE_URL et TEST_DATABASE_URL sur une base PostgreSQL locale dédiée finissant par _test, migrée à 0008. Exécuter python research/finalization/measure.py nouvelle-serie. Pour les fichiers à nom réservé, exécuter une copie des scripts pilot.py et contention.py dans un répertoire neuf. Les graines sont fixées, les identifiants de tenant sont frais. Garder les sorties précédentes.

Limites de la campagne. RAM native et RSS du serveur, durée de démarrage à froid par composant, pression disque, coût du réseau externe, p99 stabilisé et coût humain restent à instrumenter.

## Reprise T72-C3 · PostgreSQL Windows isolé

[Versions et SHA](c3/baseline.json). PG 17.12 local, Windows 11, Python 3.13.14. Aucune comparaison de débit direct avec Docker. Mesure sur machine partagée. [Avant](c3-before.json), [après](c3-after.json), [répétition 2](c3-repeat2.json), [répétition 3](c3-repeat3.json) utilisent le même measure.py. 30 observations par taille de lot. Les trois tailles 1, 8 et 32 conservent **5 instructions SQL**. Pour 32 ressources, p50 en ms 7,20 / 9,11 / 8,82 / 16,20, p95 7,79 / 14,85 / 13,49 / 18,49, débit 138,8 / 95,7 / 107,3 / 62,9 appels/s. Pic Python de 169 810 à 170 376 octets sur ce lot. CPU processus entre 156 et 281 ms. RSS natif non mesuré.

Alerte p95 et débit. Le chemin mesuré appelle reserve directement et ne charge pas Team. backend/modules/sync.py est identique à la référence. Dégradation également visible à la troisième répétition sur Topology et Transfer. Les sources communes core et billing ont changé pendant les travaux C1. Ces séries ne permettent pas d’isoler une cause. Conserver le seuil de 10 % et répéter sur hôte stable avant de conclure.

Comparaison du seul changement de client sur serveur commun dans [paired_client.py](c3/paired_client.py). Code initial relu depuis le ZIP historique et vérifié par SHA-256 avant import. Ordre des clients tiré pour chaque paire, 30 paires par taille et par série après échauffement. API ASGI et PG, prélecture des alias Windows incluse. Libération hors chronométrage. La construction du client, le verrou de journal de tâche et l’authentification initiale sont exclus.

| 32 chemins | p50 avant → après ms | p95 avant → après ms | appels/s avant → après | médiane des écarts |
|---|---|---|---|---|
| [1](c3/client.json) | 20,41 → 22,18 | 26,61 → 29,64 | 46,96 → 42,74 | +1,73 ms |
| [2](c3/client-repeat.json) | 24,72 → 25,70 | 34,26 → 35,96 | 40,04 → 37,81 | +1,49 ms |

Surcoût cohérent avec le contrôle local des segments de chemin. Hausse du p95 de 11,4 % puis 5,0 %. Le seuil de 10 % ne se reproduit pas en série 2. Aucune mise en cache des droits ni suppression de contrôle. Les petits lots ont un écart médian de +0,05 et +0,18 ms pour un chemin, +0,60 et +0,56 ms pour huit.

[Courses](c3/races.jsonl), cinq tours pour chaque taille et deux ressources en ordre inversé. Un gagnant à chaque tour. Chronométrage du premier départ à la dernière réponse, moteur et pool SQLAlchemy, création des identités exclue.

| Travailleurs | médiane ms | maximum ms | tentatives/s, conflits inclus |
|---:|---:|---:|---:|
| 2 | 3,46 | 4,09 | 552,5 |
| 8 | 36,14 | 132,69 | 109,4 |
| 16 | 66,44 | 137,58 | 174,3 |
| 32 | 62,49 | 158,09 | 320,9 |

Dans les 20 tâches appariées, médiane et débit séquentiel des cycles complets coord 1,14 ms et 825/s, registre 4,59 ms et 220/s, Sync 51,45 ms et 19,3/s. Les conflits et leur coût sont inclus. Frais fixes de création des espaces exclus. [Mesures des autres moteurs](VALIDATION-REPORT.md).
