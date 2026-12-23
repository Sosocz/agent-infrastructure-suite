# Distribution locale · version de revue

Utiliser uniquement les deux sources de [local](local/) pour cette revue. Les sorties dist et review à la racine de ce dossier sont des états de travail antérieurs. Les inventaires d’images de review correspondent au serveur final, dont le SHA-256 est resté identique. Les six capacités sont distribuées avec le profil MCP stable. Le SDK MCP 2 reste isolé.

| Source | SHA-256 | Composants source |
| --- | --- | ---: |
| [Client](local/ais-v6-client.zip) | 0970a940263059e97f1ba0f9ddd55c005aa19897fe7d707a779ae7b399d4067d | 32 |
| [Serveur](local/ais-v6-server.zip) | 1bbd3f741d49276a5903afe26e68c0b44787a25d3e4830e309fe5ad4cab210fc | 44 |

Produire une copie dans un répertoire neuf avec `python -m scripts.distribution chemin-neuf`. Les ZIP utilisent une liste positive et un manifeste interne SHA256SUMS. Deux productions de chaque ZIP ont les mêmes octets. [Vérification hors ligne](local/offline.json) sur Windows, Python 3.13, caches déjà alimentés. Après contrôle du manifeste et extraction séparée, exécuter `uv sync --offline --locked --only-group client` côté client, `uv sync --offline --locked --no-dev --extra topology` côté serveur. Les imports client et les 111 chemins OpenAPI ont été vérifiés. Dans sdk/typescript, npm ci hors ligne avec scripts d’installation désactivés et compilation réussie. Les ZIP ne contiennent ni cache de wheels ni image. Un hôte vierge doit recevoir les dépendances séparément.

## Traçabilité native

- T65 conservé. Le programme research/validation/t68.py a revérifié les archives historiques et quatre wheels verrouillés. [Sortie brute](t68.json) et [complément des notices](t68-notices.zip). NumPy 20 ELF, OR-Tools 125, pandas 45, psycopg-binary 16. Les seize chemins absents de l’inventaire Topology historique ont été traités dans T71.
- T68. Le rapport, les résultats et le répertoire annoncés par Codex2 n’étaient pas présents à la reprise. Le présent rejeu est daté de la consolidation. Il conserve le statut réel du bail et fournit une preuve reproductible distincte. La revue formelle appartient à un relecteur tiers.
- T71. Le ZIP local historique a pour SHA-256 1afc4f897f0b535941c096d56c62f835197f71bdb938c37342bd1b50112029fb, conforme au rapport. Les deux images locales reconstruites ont des tables de hachages natives et des notices identiques à celles de dist/t71-six. Leurs identités propres sont dans les preuves du présent lot.
- Base Linux amd64. 118 composants, 495 chemins natifs, 163 chemins de notices. [SBOM](review/base.cdx.json), [empreintes](review/base.evidence.json), [notices](review/base.notices.zip).
- Topology Linux amd64. 126 composants, 686 chemins natifs, 211 chemins de notices. [SBOM](review/topology.cdx.json), [empreintes](review/topology.evidence.json), [notices](review/topology.notices.zip).
- Le build Docker forcé sans réseau a échoué à l’étape uv sync. Les builds ordinaires locaux avec cache ont abouti. Compose complet avec portail validé sur dépôt. La reproductibilité binaire des images et le build Docker hors ligne depuis zéro restent ouverts.

## Obligations ouvertes

Les inventaires attestent des chemins et versions observés. La fermeture des dépendances chargées à l’exécution, les composants statiques intégrés, les textes de licence, obligations de sources et possibilités de reliaison demandent une revue par binaire et par cible. Sharp et libvips concernent le portail, exclu des ZIP. [T64](../validation/t64.md) signale 28 versions déclarées dans le composant libvips et une notice autonome manquante. Les dossiers T65 et T71 sont à confronter à la réponse documentaire de ChatGPT. Aucun visa juridique de redistribution.

## Actualisation T72-C3

Le tableau historique en tête représente la base des 427 tests. Pour la revue T72, utiliser le couple de **dist/t72-candidate** produit par C1. [Contrôle indépendant](c3/archives.json) des six ZIP. Lecture de chaque membre, noms distincts, égalité d’ensemble avec SHA256SUMS et vérification de chaque digest. Les deux fichiers intermédiaires dist/t72-c1-integration sont conservés comme références. Le serveur intermédiaire ne contient pas les dernières versions de billing et core.

- Client, 51 membres hors manifeste, SHA-256 `5e72f97a756de39274db8d2154d4420e2852a2382348ace8f6f057bee52ba3c8`.
- Serveur, 88 membres hors manifeste, SHA-256 `9c9cbe8931acfe1f65bdabfb34fa14219ff95ff02fed131883522e6f012f0ec4`.

Neuf fichiers ciblés concordent avec les sources à la vérification, dont le client de reprise. [Compose candidat de C1](../validation/t72-c1/candidate-compose.log). L’exemple de configuration du runner reste dans le [dossier de revue](c3/README.md) pour ne pas modifier le couple gelé. Une somme interne ne prouve pas l’identité de l’éditeur. Aucun visa de redistribution.
