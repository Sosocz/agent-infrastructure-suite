# Mesures et choix de réutilisation T74

## Rejeu passif

Les [résultats bruts agrégés](../research/program/pulse.json) sont calculés par [measure_pulse.py](../research/program/measure_pulse.py). Le script vérifie l’empreinte de l’archive reçue, recalcule le choix parmi quatre étiquettes et confronte ce choix à la réponse attendue. Aucune nouvelle inférence. Les exemples sont synthétiques, les sorties antérieures proviennent des bancs SmolLM et Qwen. Différentes conditions et répétitions réutilisent des cas.

| SmolLM, 12 cas de contrôle appariés | Réussites | AUROC | Brier | Brier constant | Jetons d’entrée archivés |
|---|---:|---:|---:|---:|---:|
| Contexte initial | 5 | 0,5143 | 0,2566 | 0,2670 | 1 084 |
| Contexte étendu | 5 | 0,6286 | 0,2462 | 0,2670 | 1 708 |

Le signal est la probabilité normalisée du choix parmi quatre étiquettes. La référence constante utilise la proportion de réussite du groupe de calibration en contexte initial, lissée par ajout d’un succès et d’un échec. Le score de Brier est l’erreur quadratique moyenne sur l’événement « choix correct ». L’AUROC compare toutes les paires succès et échec avec demi-crédit pour les ex æquo. Elle reste indéfinie avec une seule classe. Les trois exemples Qwen en contexte initial ne comportent aucun succès. Ces petits groupes ne justifient aucun classement général.

Pour chaque groupe de contrôle, le script masque tous les sous-ensembles possibles de résultats. Il vérifie que le nombre total de succès appartient toujours aux bornes et que chaque décision au seuil de 80 % concorde avec le lot complet. Les 12 340 configurations donnent 9 545 verdicts déterminés et 2 795 abstentions, sans verdict contraire au résultat complet. Les masques sont des cas logiques dépendants. Leur fréquence ne prédit pas la couverture en exploitation.

Le même script rejoue [l’expérience Verify](../research/commercial/exp2/REPORT.md). Les 40 références concordent avec l’oracle SQLite. Les cinq répétitions par cas donnent 200 comparaisons concordantes et 36 réponses distinctes acceptées sur 40. Aucun gain sur le contrôle classique à vérité identique n’est démontré. Les résultats des 960 réévaluations de conclusions se trouvent dans [la matrice des concepts](CONCEPTS-22.md).

```powershell
python -m research.program.measure_pulse E:/Downloads/AIS-Observabilite-bancs.zip
```

## Décisions de réutilisation

| Cible | Source ou composant | Adaptation et décision | Test ou condition |
|---|---|---|---|
| Mesure avec labels manquants | [Prediction-Powered Inference](https://arxiv.org/abs/2301.09633), [ppi_py sous MIT](https://github.com/aangelopoulos/ppi_py) | Comparateur futur si un échantillon de référence et le protocole le permettent. Aucune dépendance ajoutée. Les bornes de cohorte acceptent des omissions arbitraires. | Comparer couverture et coût à budget fixé, puis perturber le mécanisme de sélection. |
| Surveillance séquentielle | [Podkopaev et Ramdas](https://arxiv.org/abs/2110.06177) | Distinguer une alarme de dérive et une baisse du résultat mesuré. Les intervalles finis actuels concernent les lots décrits. | Calibrer les fausses alarmes sous surveillance répétée avant toute alerte en ligne. |
| Ordonnancement | [OR-Tools, Apache 2.0](https://github.com/google/or-tools) déjà utilisé | Conserver CP-SAT pour la résolution. Pour chaque groupe G testé, les tâches dont tous les agents admissibles sont dans G consomment au minimum la somme de leurs durées minimales. Diviser par la taille de G et arrondir au supérieur donne une borne de durée sous capacité unitaire. | [Oracle exhaustif sur petits cas](../tests/independent/test_schedule_bounds.py). Seuls les groupes d’admissibilité présents et le groupe global sont testés. |
| Provenance | [W3C PROV-O](https://www.w3.org/TR/prov-o/) | Référence pour un futur échange de graphes. Recheck réutilise le tri topologique et les descendants de Transfer et les règles de fraîcheur de Knowledge. | [Tests des règles et du rejeu](../tests/test_recheck.py). Aucun export RDF conforme annoncé. |

Les licences indiquées décrivent les projets consultés. La redistribution d’un binaire complet dépend des versions et des dépendances effectivement livrées. Les distributions de sources comprennent leurs notices et leur nomenclature. Aucun paquet supplémentaire installé.

## Présélection pour les autres capacités

Lecture des README et des en-têtes de licence sur GitHub. Les préfixes sont ceux des objets Git des fichiers de licence lus, sans garantie sur une version future. Les dépôts consultés ne sont pas marqués comme archivés. Ce contrôle ne mesure ni la cadence de maintenance ni la qualité du support.

| Domaine et projet | Licence consultée | Décision et essai nécessaire |
|---|---|---|
| Signal, Pulse et [OpenTelemetry Python](https://github.com/open-telemetry/opentelemetry-python) | [Apache 2.0](https://github.com/open-telemetry/opentelemetry-python/blob/main/LICENSE), 261eeb9e9f | Conserver les métriques HTTP existantes. Tester la cardinalité et l’absence de contenu sensible avant tout export de nouvelles dimensions. |
| Compression, observations et [Arrow](https://github.com/apache/arrow) | [Apache 2.0](https://github.com/apache/arrow/blob/main/LICENSE.txt), c79575b97b | Comparer les lots colonnaires au JSON du SDK sur les mêmes versions et nulls. Coût additionnel des bibliothèques natives à mesurer avant intégration. |
| Reprise de missions et [Temporal Python](https://github.com/temporalio/sdk-python) | [MIT](https://github.com/temporalio/sdk-python/blob/main/LICENSE), c7f1b9e7e8 | Candidat comme client de Sync. Tester une interruption après effet externe et avant retour réseau. Conserver la distinction entre reprise du workflow et preuve du résultat. |
| Autonomie graduée et [OPA](https://github.com/open-policy-agent/opa) | [Apache 2.0](https://github.com/open-policy-agent/opa/blob/main/LICENSE), 8f71f43fee | Comparer une politique versionnée aux contrôles locaux sur les mêmes entrées. Tester la révocation entre décision et effet, le refus sur panne et la latence. |
| Réseau de connaissances et [OpenFGA](https://github.com/openfga/openfga) | [Apache 2.0](https://github.com/openfga/openfga/blob/main/LICENSE), 4959a5e50d | Évaluer les droits de partage par relation sur organisation, ressource et version. Refuser les réemplois après retrait. Le stockage des relations et sa synchronisation restent à chiffrer. |
| Isolation réseau et [Calico](https://github.com/projectcalico/calico) | Fichier de licence racine non confirmé durant cette lecture | Aucune intégration. Dépend de la cible réseau réelle et d’une vérification précise des artefacts distribués. |

Une revue des dépendances transitives et des avis de sécurité reste nécessaire pour chaque nouvel artefact envisagé. Aucun de ces candidats n’apporte seul la preuve qu’un effet externe a eu lieu.
