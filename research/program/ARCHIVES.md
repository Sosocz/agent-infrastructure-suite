# Archives AIS — contrôle du 20 décembre 2026

Les dix ZIP `AIS-ASTRA-*` ont chacun un manifeste SHA-256 complet et concordant, de HANDOFF à RESEARCH-V6-PROVISOIRE. Le caractère provisoire de V6 reste inchangé. Le lot Ultra du 17 décembre et le manifeste global d’AUDIT-RC2 concordent aussi. **Les listes historiques de RC2 et des deux lots solo ne permettent pas de reproduire toutes les empreintes annoncées.** Conserver les originaux et leurs écarts.

## Périmètre et résultats

| Emplacement | ZIP lus | Couverture intégrale par empreintes internes |
|---|---:|---:|
| Racine de `E:/Downloads`, sélection AIS et bilans associés | 31 | 12 |
| Racine AIS et arborescence `research/` du dépôt | 14 | 12 |
| ZIP contenus dans ces lots, doublons compris | 33 | 27 |

Les 78 lectures ont abouti avec contrôle CRC de chaque membre. Il y a 48 contenus ZIP distincts par SHA-256, dont 27 entièrement couverts. Les notices nommées par leur SHA-256 comptent dans cette couverture. Parmi les 31 téléchargements, 17 n’ont aucune liste reconnue et deux seulement des listes partielles. Sur 24 annexes séparées, 18 ont une copie de même nom et de mêmes octets dans un ZIP de premier niveau. Les six autres sont Horizon Web, plan T72, contre-expertise V6, conclusions corrigibles, rejeu des conclusions et contrôles V6.

Le rapport [archives.json](archives.json) distingue la couverture du lot (`complete`) et les erreurs de chaque liste (`manifests`). Une liste secondaire peut décrire une autre révision même si elle est elle-même correctement archivée.

- **AUDIT-RC2** présente 23 divergences dans `research/finalization/c3-infrastructure/SHA256SUMS`, 17 dans `research/finalization/c3/SHA256SUMS` et deux dans `research/validation/t73-c2/SHA256SUMS`. Certains écarts concernent du code, notamment Economics, Runtime et Verify. Les écarts ne permettent pas à eux seuls d’attribuer une cause.
- **Solo source et validation du 18 décembre** présentent chacun six divergences dans les deux listes C3. Il manque aussi `research/t65/AIS-T65-native.zip` dans les deux lots. La copie du dépôt porte bien le SHA-256 attendu, qui commence par `beeebff89c70`. Aucune réinjection effectuée.

## Rapprochement avec AIS

Les comparaisons portent sur les fichiers du répertoire de travail connus de Git, y compris les ajouts non ignorés. Le champ `sources` sépare les octets identiques, les chemins différents en contenu et les membres sans rapprochement. `source_snapshot` identifie les couples chemin et empreinte comparés pour ce lot. Les cartes de R1, R2 et V2 pointent sur leurs répertoires de référence, avec respectivement 3/3, 3/3 et 9/9 fichiers identiques. Deux fichiers du lot T64 concordent avec `research/t65/`. Un prototype sans correspondance explicite reste non rapproché.

Les 119 couples méthode et chemin de RC2 et les 117 de chaque lot solo source et validation existent dans `schemas/openapi.json`. Les définitions locales de trois GET diffèrent pour les jobs, l’aperçu de facturation et l’usage. Cinq routes expérimentales distinctes de HANDOFF, DEMO, INTEGRATION et V3 à V5 manquent sous leur désignation exacte. Voir `openapi` par lot. Ce contrôle ne résout pas les références de schémas et ne vérifie ni les droits, ni le comportement, ni la compatibilité des clients.

## Où retrouver les travaux

- HANDOFF, DEMO, FUNDAMENTAL, INTEGRATION, INDUSTRIALIZATION, MASTER-HANDOFF et RESEARCH-V3 à V6 portent le préfixe `AIS-ASTRA-`. Les rapports Codex et Claude figurent notamment dans `coord/` des lots solo. Les bilans Astra existent aussi en annexes.
- Les ZIP `AIS-RD-T59-T62`, `AIS-C3-RD-deleguee` et `AIS-Promptfoo-LangSmith-pilote` ont été retrouvés. Les travaux sur l’interopérabilité latente incluent `AIS-interoperabilite-latente.md` dans `AIS-bancs-latents-reproductibles.zip`.
- Les rapports Astra et Dot Readiness, Observabilité, Variabilité des sessions et Capacités d’observation passive correspondent aux ZIP Readiness, Observabilite, Sessions et Observation-passive. Les [travaux collectifs du dépôt](../collective/README.md) traitent de quorums et de transfert. La mesure des capacités de modèles demande une validation distincte. Aucun lot autonome intitulé « 22 concepts » ou « mesure collective » identifié dans ces emplacements. Le [précédent inventaire](../AIS-MASTER-INVENTORY.md) décrit vingt concepts. La liste de vingt-deux figure dans la section 6 de la demande.

## Reproduction depuis la racine

```powershell
.venv/Scripts/python -B scripts/ais_archives.py E:/Downloads
.venv/Scripts/python -B -m pytest -p no:cacheprovider tests/test_ais_archives.py
```

Le script affiche le rapport. Ajouter `--write` pour actualiser le JSON du dépôt. Les écarts sont consignés dans le JSON, le code de sortie seul ne donne aucun verdict. Le filtre de noms est dans [le script](../../scripts/ais_archives.py). Le répertoire de distribution racine, les autres dossiers personnels et les services distants sont hors périmètre. Les ZIP sont lus en mémoire sans extraction ni exécution, avec au plus 64 Mio par fichier, 128 Mio décompressés cumulés par lot, 5 000 membres par ZIP et trois niveaux imbriqués. Aucun ancrage externe des empreintes ni signature d’auteur vérifiée. Ces contrôles ne reproduisent pas les mesures scientifiques des archives.
