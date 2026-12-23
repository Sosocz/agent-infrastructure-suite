# Recette consolidée T76 du 20 décembre 2026

**Décision.** Les correctifs des quatre agents (Claude, Codex1, Codex2, Codex3), coordonnés par Agent Sync, sont consolidés. Chaque développement a été relu et contre-testé par un autre agent. La suite complète passe sur PostgreSQL isolé avec un rôle applicatif restreint. Les distributions sont reproductibles octet pour octet. Le pilote hors dépôt réussit en installation neuve et en mise à niveau depuis T75. Recette locale uniquement : aucune validation en production, aucun commit, push, déploiement, publication ni dépense. Supervisor reste en pause. Frontend non modifié.

## Résultats

| Contrôle | Résultat |
|---|---|
| Suite Python complète | 773 tests réussis, aucun échec, aucun saut, 189 s. Le premier passage avait 3 échecs : des inventaires d’outils MCP figés sans le nouvel outil quorum. Ils sont corrigés. Rapport privé `.local/t75/t76-final2.xml`. |
| SDK TypeScript | 11 tests réussis, dont la parité des routes. |
| Lint | `ruff check` conforme sur backend, SDK, tests, scripts, intégrations et recherche. |
| Distributions | Générées deux fois et identiques. Client `35055274841909ecd22a694f0921154f3962dbdc86d00dd7d6d31add10a7db00`, serveur `4d5e6cf8454e3de8f6d7d40ec9796395f44d8e4f17addaf1efbbfa7e89efd74b` (`dist/t76-final`). Ces octets sont ceux testés par le pilote. Les ZIP contiennent les guides et les lots intégrés après le gel : une reconstruction depuis l’arbre courant donne d’autres empreintes et demande un nouveau pilote. |
| Pilote hors dépôt | `scripts/t75_pilot.py` sur les ZIP T76 : 34 contrôles sur 34. Couvre une installation neuve, puis une mise à niveau T75 → T76 sur la même base, via SDK TypeScript et MCP, avant et après redémarrage. Rapport sans secret archivé dans `.local/t76-claude/pilot`. |
| Graphify | Carte commune rafraîchie après consolidation : 4 487 nœuds, 12 272 arêtes, extraction AST locale, aucun appel de modèle. |

## Livré et relu pendant T76

| Lot | Auteur | Relecture | Preuve |
|---|---|---|---|
| Graphify : installation vérifiée (Graphify-Labs/graphify 0.9.131, licences Apache-2.0 et MIT), carte commune, skill et hooks consultatifs Claude, MCP local pour Claude et Codex | Claude, Codex1 | croisée | `scripts/ais_graphify.py`, `scripts/graphify_benchmark.py`, `research/program/graphify-t76.json` |
| Pulse et Signal sous le compteur Audit, crédits, quotas, isolation entre organisations | Claude | Codex | [test_t76_metering_isolation.py](../tests/api/test_t76_metering_isolation.py) |
| Parité dynamique REST, SDK Python et TypeScript, MCP : 52 routes sur 52 pour les six produits. Seule exclusion MCP, documentée : la révocation Verify/Audit. 5 outils MCP de lecture ajoutés (Sync inbox, members, tasks, reservations, lecture d’un transfert) et outil quorum. | Claude | Codex1 | [test_t76_parity.py](../tests/api/test_t76_parity.py), `sdk/typescript/test/parity.test.mjs` |
| Adaptive : obligation critique perdue si elle est passée en itérateur | Codex2 | Claude, Codex1 | `tests/test_r11_r12_experimental.py` et contre-test itérateur/générateur |
| Hook de réservation : un dossier réservé protège ses fichiers, comparaison par composant | Codex3 | Claude (14 cas), Codex1 | `tests/api/test_agent_team.py` |
| Pulse : comparaison refusée si la règle Verify diffère | Codex2 | Claude, Codex1 | `tests/test_pulse.py` |
| Preview : prévisualisation d’actions sur graphe déclaré, `can_execute=false`, expérimental | Codex1 | Claude (oracle sur 500 graphes orientés sans cycle, aucun écart) | `tests/test_preview_engine.py` |
| Independence : oracle CP-SAT exact contre les bornes | Codex2 | Claude, Codex1 | `tests/independent/test_independence_oracle.py` |
| Quorum Independence : moteur, route `POST /v1/independence/quorum`, SDK, MCP | Codex2, Claude (MCP, TS) | Claude (oracle sur 400 cas, aucun écart) | `tests/independent/test_quorum.py`, test API quorum |
| Transfer : témoin partagé et sélection obligatoire figée en tuple | Codex3 | Claude, Codex1 (OR-Tools 9.15) | `tests/api/test_transfer_evidence.py` |
| SignalFollower : revérification après expiration au repos, reprise après perte de l’état local | Codex3 | Claude, Codex1 | `tests/api/test_t75_signal.py` |

## Mesures à comparateur équitable

Banc de Codex2 `python -m research.program.t76_perf`, résultat dans `research/program/results/t76-perf.json`. Les sorties des deux méthodes sont vérifiées égales. L’ordre est alterné, avec 2 échauffements et 11 paires. Médianes en millisecondes : Adaptive 0,87 contre 0,98 pour Bellman ; Independence 0,041 contre 9,67 pour l’énumération ; Topology 3,29 contre 4,73 pour l’énumération ; Preview 1,79 contre 32,94 pour des appels isolés. Limite : un seul cas synthétique par moteur, sans HTTP ni PostgreSQL. Ces chiffres ne se généralisent pas.

Graphify : une recherche de symbole coûte environ 0,7 k tokens par MCP, contre 48,9 k pour une lecture de fichier entier. Latence médiane : 2,3 ms en MCP chaud, 84 ms pour une recherche Python. Limite : 5 symboles connus d’avance, les questions larges ne sont pas mesurées.

## Inventaire

La matrice commune [matrix-t76.json](../research/program/matrix-t76.json) (Codex1) couvre les six produits, les huit modules historiques, les 31 capacités, les 22 concepts et Pulse, avec routes, outils MCP, nœuds du graphe et dépendances verrouillées.

- **Capacités historiques :** 12 implémentées, 9 partielles, 9 fusionnées, 1 absente.
- **Concepts :** 5 livrés, 9 prototypes, 7 non démontrés, 1 écarté.
- **Pulse :** livré.

Le cahier des charges détaillé est copié octet pour octet dans [MASTER-ENGINEERING-V2.md](../research/program/MASTER-ENGINEERING-V2.md), SHA-256 `6F719BD30CD34F704D5ED1E22EB4E077D61F2DFA4F8AC33FB6D96F12845BB1AB`. Le titre source ne porte pas la mention V2.

## Problèmes ouverts

| Problème | Responsable | État |
|---|---|---|
| SignalFollower : deux processus sur le même fichier d’état peuvent perdre des révisions | Codex3 | Verrou OS prêt et testé dans un environnement isolé, intégration après T76 |
| Quorum : des domaines équivalents gaspillent le budget d’énumération (3 500 domaines identiques donnent des bornes [1, 5] au lieu de 5) | Codex2 | Fusion des masques identiques à intégrer |
| Quorum : le résultat enregistré ne contient ni les budgets de défaillance ni les hypothèses | Codex2 | À ajouter |
| Perte du fichier d’état Signal : le verdict est reconstruit, mais l’historique local des révisions est perdu | — | Limite documentée |
| `team_reserve` au-delà de 60 minutes : 422 sans détail | Sync | Message d’erreur à préciser |
| Révocation Verify/Audit absente du MCP | — | Choix documenté : décision réservée à l’API et au SDK |
| Valeur de la information exacte (V4) à intégrer comme contrat d’observation, sortie conseil seule | Codex2 | Après quorum |
| Prédiction et sélection automatique de modèle dans Pulse | — | Non activées faute d’évaluation prospective |
| Mutualisation entre organisations | — | Non construite : exige un consentement séparé et révocable |
| Concepts non démontrés (07, 08, 13, 14, 16, 17, 20) et interopérabilité latente (22) | Codex1, Codex2 | Selon la matrice |

## Reproduire

```powershell
python .local/t75/pg.py start
```

```powershell
python -m scripts.distribution dist/t76-final
```

```powershell
python -m scripts.t75_pilot --work E:\ais-pilot-t76 --server dist/t76-final/ais-v6-server.zip --client dist/t76-final/ais-v6-client.zip --t74-server dist/t75-final/ais-v6-server.zip --t74-client dist/t75-final/ais-v6-client.zip
```
