# Recette locale T74 du 20 décembre 2026

La recette suivante est la [recette T75](T75-STATUS.md). Ce document reste la référence T74.

**Décision.** Les distributions de sources client et serveur ont passé les contrôles locaux ci-dessous. Le programme complet reste ouvert. Aucune publication, dépense, modification du frontend ou remise en marche de Supervisor.

## Changements testés

- [Pulse](AIS-PULSE.md) fixe le périmètre des missions et l’observateur, journalise les corrections sous verrou de ligne, calcule la dette de preuves et compare deux cohortes compatibles. La revue indépendante a identifié deux cas corrigés. Un changement de séparation interdit la comparaison. Une empreinte déjà utilisée sur la même unité ne renouvelle pas la preuve.
- [Recheck](../backend/engines/recheck.py) propage les effets des dépendances sur les conclusions. Une vérité manquante ou périmée peut imposer une nouvelle vérification. Le rejeu par lots reste local.
- Les contrôles de certificats de Verify et Audit sont disponibles dans MCP. La révocation demeure accessible par API et SDK.
- Topology tient compte de la charge imposée aux groupes d’agents admissibles. Sur le cas témoin la borne de durée passe de cinq à six unités, optimum confirmé par énumération. Le résultat ne prédit pas la durée réelle du travail.
- Les [expériences](SCIENTIFIC-REFERENCES.md) réutilisent les sorties existantes de deux familles de modèles et une référence SQL indépendante. Les [archives](../research/program/ARCHIVES.md) restent intactes.

## Exécution

| Contrôle | Résultat et portée |
|---|---|
| Python | 714 tests réussis, aucune erreur, aucun saut, 151,333 s. Trois avertissements de dépréciation SWIG. Rapport local privé `.local/t74/final.xml`. |
| PostgreSQL | 17.12 local, cluster T74 séparé sur boucle locale, base t74_test, migration 0010. Le scénario de connexion avec un rôle restreint passe. |
| MCP | Six profils, pile stable et interpréteur v2 isolé pour les scénarios prévus. Inscription de cohorte et statut testés sur la passerelle Audit stable. |
| TypeScript | Compilation puis 9 tests réussis. Le routage des nouvelles méthodes est vérifié avec un transport simulé. |
| Ruff | Conforme sur backend, sdk/python, tests, scripts et research/program. |
| Sources extraites | 101 rapports synthétiques écrits en 1,029 s sur un passage SDK vers ASGI en processus et PostgreSQL. Pagination 100 puis 1, lecture MCP, 81 succès, 20 échecs et Recheck vérifiés. Ce temps ne mesure ni réseau distant ni débit soutenu. |

Le premier lancement général a signalé un attendu MCP obsolète, un saut faute d’interpréteur v2 configuré et un problème de droits dans le répertoire temporaire Windows partagé. Le résultat retenu provient d’une nouvelle exécution complète, avec la liste exacte des droits observateur, l’interpréteur v2 séparé et un chemin temporaire neuf.

Pour reproduire, utiliser la [procédure de développement](../README.md), un cluster dédié et deux URL privées TEST_DATABASE_URL et TEST_ADMIN_DATABASE_URL visant la même base de test. Configurer AIS_TEST_V2_PYTHON avec l’interpréteur isolé de `integrations/mcp_v2`. Ne pas réutiliser le répertoire temporaire d’une autre recette.

```powershell
$env:PYTHONPATH="$PWD/sdk/python;$PWD"
$lot = [guid]::NewGuid().ToString("N")
python -m pytest -p no:cacheprovider tests sdk/python/tests --basetemp=".local/pytest-$lot" --junitxml=".local/$lot.xml"
npm test --prefix sdk/typescript
python -m ruff check backend sdk/python tests scripts research/program
python -m scripts.distribution "dist/$lot"
```

## Livrables de sources

Les deux ZIP de `dist/t74-final/` ont été reproduits octet pour octet dans un autre dossier. Le nom v6 est celui du générateur de distribution historique. Les manifestes SHA256SUMS ont été recalculés. Extraire chaque ZIP dans un répertoire neuf avant import. L’import Python directement depuis le ZIP serveur échoue pour le paquet backend.modules. Le test après extraction réutilise les dépendances locales.

| Fichier | Membres hors manifeste | Composants SBOM | SHA-256 |
|---|---:|---:|---|
| ais-v6-client.zip | 65 | 32 | `eaa63b4356d15bd1d5e55117fddc43d9ec2ecbac9c45a20accbbc0f35511aadb` |
| ais-v6-server.zip | 118 | 44 | `f567111715151d2cc2d610f5d9e29babcbe6b399c3b147388c38d5fa5160a6e7` |

Les ZIP initiaux de `dist/t74/` restent conservés pour traçabilité. Les ZIP de référence sous `dist/t74-final/` préservent les noms des schémas Claim et Fact de Sync et Verify. Les classes RecheckClaim et RecheckFact évitent une collision de noms OpenAPI. Le [test de compatibilité](../tests/api/test_pulse_api.py) vérifie les deux références et l’égalité du schéma publié avec celui de FastAPI.

Lors du test des dossiers extraits, quatre sessions supplémentaires ont reçu les 30 résultats de contrôle SmolLM et Qwen des conditions initiale et enrichie. Les décomptes PostgreSQL concordent avec les sorties archivées, soit 5/12 et 5/12 pour SmolLM, 0/3 et 1/3 pour Qwen. Le test utilise des clés opérateur sur la base de recette.

## Points ouverts

La [matrice](CAPABILITY-MATRIX.md) est une analyse statique complétée par des revues ciblées et des tests. La revue sémantique de chaque source et les 22 fiches de qualification approfondies restent à compléter. Le [programme](MASTER-PLAN.md) précise les dépendances. Les travaux à poursuivre incluent la validation terrain des six produits, le rapprochement automatique avec Verify, la prévision calibrée, le diagnostic causal, la mutualisation consentie, les tests adaptatifs, l’interopérabilité latente et l’industrialisation des autres concepts.

Aucune nouvelle image de conteneur, validation de licence binaire, facturation réelle, restauration à un instant donné, certification indépendante du système complet ou mesure à l’échelle de production dans cette recette.
