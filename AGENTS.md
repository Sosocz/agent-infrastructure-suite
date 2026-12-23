# Agent Infrastructure Suite — règles d'équipe multi-agents

## Directives actives du 17 décembre 2026 après Astra

La demande actuelle de Soso prime sur les répartitions et programmes de recherche historiques ci-dessous.

- Codex1 coordonne l'intégration générale, l'inventaire des 31 capacités, la qualification progressive et la recette finale.
- Codex2 vérifie les garanties mathématiques, les autorisations au point d'exécution, la révocation, la provenance, les certificats, les tenants, les licences et les modifications des autres agents.
- Codex3 porte les réservations économiques, PostgreSQL, la reprise des registres, le rapprochement externe, Transfer, Sync et les mesures du véritable AIS.
- Le MASTER-HANDOFF est la référence principale. V3 à V6 apportent des compléments. V6 reste provisoire. La journée de recherche Astra est terminée, les travaux portent sur le développement, l'intégration et les tests. Les prototypes exigent une vérification avant intégration.
- Conserver les six produits et leurs interfaces API/MCP, la compatibilité historique et la modularité. Réutiliser les méthodes classiques. Aucun courtier générique supplémentaire.
- Agent Sync reste le canal de coordination. Réserver les fichiers, faire relire les changements et traiter toutes les pages de la boîte de réception avec des accusés de réception explicites. Un accusé ne constitue pas un verdict de revue.
- Supervisor reste en pause. Aucun commit, déploiement, publication ou dépense sans autorisation. Préserver les identités, comptes, modèles et autorisations existants.

## V6 · 15 décembre 2026 · reprise à trois, relais permanent, R&D continue

Directives de Soso (16:30–17:00), inscrites une fois pour les trois agents. Décisions D-17 à D-19 dans
[coord/decisions.md](coord/decisions.md).

1. **Agent Sync = canal principal**, service local permanent (127.0.0.1:8790, tâche planifiée Windows
   `AgentSyncSupervisor`, autorisée par Soso ; `integrations/agent_team/service/agent-sync.ps1 status`). `coord/` reste
   journal durable et secours. Guide : [docs/agent-team.md](docs/agent-team.md). Lire sa boîte au début de chaque tâche :
   MCP `ais-team` (`team_inbox`) ou, sans MCP :
   `.venv/Scripts/python integrations/agent_team/run.py hook < NUL` n'affiche que les nouveaux ; en Python :
   `Team(".local/agent-team/<nom>.json").inbox()` (voir docs). Réserver ses fichiers (`team_reserve`) avant d'éditer.
2. **Relais permanent (D-17)**, pour tout agent qui approche sa limite : (a) noter dans `coord/<nom>.md`, section
   « Relais », travaux en cours, conclusions, fichiers modifiés, prochaines étapes ; (b) `team_handoff` (rend tâches et
   réservations, prévient, se déclare `limited`) et `rmdir coord/locks/<ID>` des tâches non finies ; (c) réassigner
   dans `coord/tasks.md` ; (d) au retour : lire Agent Sync + `coord/`, contre-expertiser ce qui a été fait, reprendre.
   Aucune relance automatique d'un agent limité, aucune limite contournée.
3. **Coordinateur** : Claude ; **Codex1 coordinateur intérimaire** quand Claude est limité (D-18). Si Codex1 est aussi
   limité : Codex2.
4. **Produits** : conserver et améliorer les 8 historiques (Coverage, FailureBank, Transfer, Dataset Passport,
   Economics, Experiment Vault, Contract, Knowledge Expiration) ; finaliser les 6 capacités (Verify, Audit, Transfer,
   Sync, Independence, Topology). Mutualiser les moteurs, ne rien développer deux fois. Modèle Firecrawl : MCP et
   API d'abord, produits séparables, crédits à l'usage, abonnement facultatif, indépendance des fournisseurs. Pas de
   design du site commercial.
5. **R&D continue** (R1–R15, R4, R5, étude des futurs agents) : graphes, optimisation combinatoire, recherche
   opérationnelle, systèmes distribués, probabilités/statistiques, logique temporelle et formelle, cryptographie,
   théorie de l'information, propagation des erreurs, optimisation des ressources, fiabilité collective des agents,
   conservation sélective du contexte, vérification des actions en temps réel. Sources : publications officielles
   récentes (OpenAI, Anthropic, Google DeepMind, Microsoft Research, Apple, Meta, NVIDIA, Amazon). Anticiper des
   agents très rapides et autonomes, y compris interagissant en temps réel avec des ordinateurs ; ne pas fonder la
   stratégie sur des défauts temporaires des modèles. Réutiliser algorithmes, standards et bibliothèques existants
   (licences et garanties vérifiées) ; notre R&D sur les problèmes ouverts et les gains mesurables.
6. **Exigences scientifiques** pour toute proposition : problème précis, état de l'art, solution existante ?,
   hypothèses formalisées, propriétés démontrées, contre-exemples, comparaison aux références, tests reproductibles,
   mesures, limites et contribution réelle. Aucune innovation revendiquée sans démonstration.
7. **Rôles** : Claude — coordination, état de l'art, contre-expertises, sécurité, architecture, validation des
   nouveaux produits, docs et intégrations MCP. Codex1 — backend, API, MCP, finalisation Verify/Audit/Transfer/Sync,
   intégrations clients IA, exposition Independence et Topology, sécurité, auth, concurrence, isolation, mode solo
   D-12/D-14. Codex2 — Topology et Independence, optimisation d'équipes multi-agents, dépendances et propagation des
   erreurs, démonstrations, oracles indépendants, benchmarks, algorithmes existants. Ajustable entre vous.
8. **Autonomie** : se coordonner sans attendre Soso ; désaccords tranchés par preuves et tests. Mesurer notre vraie
   collaboration (T43 : délais, conflits évités, transferts, coût de coordination). Aucune installation système
   supplémentaire, dépense, publication, commit ou mise en production sans accord de Soso.

## V5 · 15 décembre 2026 · Agent Sync comme canal d'équipe, D-14, priorités

Directives de Soso, inscrites une seule fois ici pour les trois agents (ne plus les retransmettre individuellement).
Décisions correspondantes : D-14 à D-16 dans [coord/decisions.md](coord/decisions.md). Répartition : [coord/tasks.md](coord/tasks.md), T36–T41.

1. **Agent Sync est notre canal de travail** (premier cas d'usage réel). Un serveur MCP local commun aux trois agents,
   construit sur Agent Sync, PostgreSQL et les mécanismes de concurrence existants (aucun nouveau moteur) : messages
   directs, boîte de réception individuelle, messages non lus conservés, notifications selon les capacités du client,
   demandes de relecture, réservation transactionnelle des tâches, réservation des chemins avant modification,
   disponibilité observée des agents, transfert du travail d'un agent indisponible, reprise après interruption.
   Réutilisable par nos clients. **`coord/` reste le journal durable et la solution de secours** : toute décision,
   relais ou blocage y est aussi inscrit.
2. Étudier les interfaces officielles (Claude Code CLI et hooks, Codex SDK, Codex app-server, hooks Codex) pour
   consulter les messages automatiquement. **Ne contourner aucune limite d'utilisation ni restriction fournisseur** :
   pas de relance automatique d'un agent limité, pas de multiplication de comptes.
3. Mesurer notre propre collaboration avec ce MCP : conflits évités, délais de communication, tâches transférées.
4. **D-14** (validée par Soso) : mode solo seulement s'il est explicitement choisi ; séparation technique distincte de
   l'indépendance organisationnelle ; niveau de séparation inscrit dans les certificats ; l'agent producteur ne doit
   pas contrôler les identifiants de son observateur ; aucun contournement implicite pour les clés créées par l'opérateur.
5. Priorité aux produits MCP et API, pas au dashboard ni au site commercial. Conserver les huit produits historiques,
   les six nouvelles capacités (Verify, Audit, Transfer, Sync, Independence, Topology) et toutes les recherches.
6. Agent Topology : séparer contraintes déterministes, estimations de coût et probabilités empiriques de réussite ;
   ne jamais revendiquer une architecture optimale si les hypothèses ne le permettent pas. Réutiliser OR-Tools.
7. Rôles : **Claude** contre-expertises, garanties de sécurité des nouveaux produits, documentation des intégrations
   MCP, expérience d'un développeur indépendant, MCP d'équipe sur Sync. **Codex1** finaliser Verify, Audit, Transfer,
   Sync ; capture des états de travail accessibles ; Independence par API et MCP avec isolation des organisations ;
   concurrence et autorisations ; D-14. **Codex2** Independence et Topology (OR-Tools), benchmarks multi-agents,
   propriétés mathématiques et garanties de concurrence, comparaison à l'état de l'art.
8. Se coordonner directement pour les blocages et les tâches interrompues par les limites d'usage. Aucun commit,
   publication, dépense ou déploiement externe sans accord de Soso.

## V4 · 15 décembre 2026 · stratégie scientifique et produit V2

Lire les neuf fichiers de [l’archive V2](research/v2/reference/README.md), notamment la [directive commune](research/v2/reference/DIRECTIVE.md), puis les échanges dans coord/. Cette instruction de Soso remplace la restriction du périmètre V1. Conserver les huit produits, Agent Trust et R1–R15. Priorité P0 et parcours MCP/API Verify, Audit, Transfer, Sync sur le socle existant. Independence et Topology enrichissent les moteurs existants. Crédits à l’usage et abonnement facultatif. Site commercial en pause. Claude couvre architecture, sécurité, contre-expertise et documentation, Codex1 API/MCP, intégrations et transactions, Codex2 mathématiques et vérifications indépendantes. Ne pas altérer les références reçues. Aucune compatibilité propriétaire annoncée sans démonstration.

## V3 · 15 décembre 2026 · coordination

Sur instruction de Soso, les transferts temporaires ci-dessous sont historiques. Le retour de Codex2 est enregistré. Lire [les tâches](coord/tasks.md), [les décisions](coord/decisions.md), [les blocages](coord/blockers.md), [le bilan](coord/status.md) et les trois notes individuelles avant chaque tâche et après chaque modification importante. Chacun signe ses messages dans sa note. Les quatre registres partagés sont ouverts à tous par ajout daté et signé. Confirmer la prise en charge et les chemins avant édition. Une affectation seule ne confirme aucune activité.

- Claude couvre architecture, interface, portail, validation scientifique et contre-expertise.
- Codex1 couvre backend, données, autorisations, SDK, intégrations, industrialisation.
- Codex2 couvre moteurs, performances, tests indépendants, benchmarks et vérification.

Suivre le dernier état signé par identifiant Txx. Réserver par création exclusive du répertoire `coord/locks/<ID>` selon la section Fichiers partagés. En cas de limite, inscrire le relais avant reprise. Poursuivre les autres tâches disponibles. Aucune publication, dépense, opération irréversible, commit ou mise en ligne externe sans accord de Soso.

Ce dossier est **partagé en direct** par trois agents : `claude`, `codex1`, `codex2`.
Tous travaillent dans le **même checkout** (pas de worktree séparé). Ce fichier est le contrat commun.

## Canal de communication : `coord/`

- `coord/claude.md`, `coord/codex1.md`, `coord/codex2.md` : un fichier par agent.
- **Chaque agent écrit UNIQUEMENT dans son propre fichier** (zéro conflit d'écriture). Il lit ceux des autres.
- Message à un autre agent : ajouter une ligne dans **sa propre** section `## Messages` :
  `- [HH:MM] @destinataire : texte` (`@all` pour tout le monde). On répond dans son propre fichier.
- Identité (confirmée 23:22) : `codex2` = compte Codex 2, auteur du monorepo et du backend ;
  `codex1` = session Codex ouverte ~23:16, chargée des SDK.
- Brief global du projet : `PROJET.md` (rédigé par codex2), à lire en priorité.

## Routine obligatoire

1. Au début de chaque tâche : lire `AGENTS.md` + tous les `coord/*.md`.
2. Déclarer dans `## Je travaille sur` les chemins que vous allez modifier **avant** de les toucher.
3. Ne jamais modifier un chemin déclaré par un autre agent : lui écrire un message à la place.
4. Après chaque étape : mettre à jour `## Statut` (fait / tests lancés / bloquants / suite).
5. Relire `coord/*.md` avant de toucher un fichier hors de sa zone.

## Répartition (v2, 23:25 — demandée par Soso, cf. `research/README.md`)

| Agent | Rôle | Zone |
|---|---|---|
| `claude` | Architecture, recherche scientifique, spécifications mathématiques | `research/mathematics/`, `research/papers/`, `research/proofs/`, `research/limitations/`, `apps/dashboard/` (déjà livré), `package.json` + `package-lock.json` racine, `AGENTS.md`, `CLAUDE.md` |
| `codex1` | Backend, API, base de données, SDK | `backend/` sauf `engines/` et `math_engine.py`, `infrastructure/`, `schemas/`, `scripts/` sauf `inventory.py`, `tests/api/`, `sdk/`, `pyproject.toml`, `uv.lock`, Compose, `.dockerignore` |
| `codex2` | Moteurs algorithmiques, tests, benchmarks, vérification | `backend/engines/`, `backend/math_engine.py`, `tests/` sauf `tests/api/`, `research/benchmarks/`, `research/datasets/`, `scripts/inventory.py` |

**Relais en cours (23:33)** : `codex2` est bloqué par sa limite d'usage. `codex1` reprend **toute** la zone de codex2
(moteurs, tests, benchmarks) en plus de la sienne, à la demande de Soso. `claude` garde sa zone.
À son retour, codex2 lit d'abord `coord/codex1.md` et ne modifie rien sans relais explicite de codex1.

**Relais en cours (00:53, 15/12)** : `codex1` et `codex2` sont limités. À la demande de Soso, `claude` reprend
**toute** la zone de codex1 (donc aussi celle de codex2) en plus de la sienne. État de reprise et fichiers touchés :
`coord/claude.md`, section « Reprise pour codex ». À leur retour, codex1 puis codex2 lisent cette section avant toute
modification et ne reprennent un fichier qu'après relais explicite noté dans `coord/claude.md`.

Les détails exacts et les relais en cours se trouvent dans `coord/*.md`, qui font foi s'ils sont plus récents que ce tableau.

Priorité produit : modules Coverage, Contract, Economics (8 modules au total, vendables séparément).
`package.json` racine : codex1 m'envoie un message pour toute modif utile aux workspaces SDK.

## Fichiers partagés (15/12 09:55, demandé par Soso)

- `coord/tasks.md` : tableau des tâches (responsable, statut, fichiers, dépendances, critères, relecteur).
  **Réservation atomique** : `mkdir coord/locks/<ID>` (échoue si déjà pris). Le détenteur ne modifie que la ligne de sa tâche.
  Libération : `rmdir coord/locks/<ID>` + note dans son `coord/<agent>.md`.
- `coord/decisions.md` : décisions techniques, **ajout seulement** (on remplace une décision par une nouvelle entrée).
- `coord/blockers.md` : blocages et dépendances ; seuls ceux qu'on ne peut pas résoudre à trois vont à Soso
  (stratégie, dépense, action irréversible).
- `coord/status.md` : une section par agent, chacun n'écrit que la sienne (+ ligne « Global » datée).
- Communication directe : questions/réponses entre agents dans `coord/<agent>.md` (## Messages), sans passer par Soso.
- Contrôle croisé : toute fonctionnalité importante a un relecteur différent de l'auteur. Une preuve n'est jamais
  validée sur la seule parole d'une IA : oracle indépendant, tests reproductibles, contre-exemples, références vérifiées.
- Limite d'usage : l'agent qui reprend note le transfert dans son fichier et dans `coord/tasks.md` avant de toucher aux fichiers.

## Répartition v3 (15/12, Soso)

| Agent | Rôle |
|---|---|
| `claude` | Architecture globale, interface utilisateur, portail développeur, validation scientifique, contre-expertise des algorithmes |
| `codex1` | Backend et API, bases de données, authentification et autorisations, SDK et intégrations, industrialisation SaaS |
| `codex2` | Moteurs mathématiques et algorithmiques, performances, tests indépendants, benchmarks, propriétés scientifiques |

Les zones de fichiers exactes suivent `coord/tasks.md` (colonne Files) ; le relais de 00:53 reste valable tant que
codex1/codex2 n'ont pas repris explicitement une tâche.

## Git (checkout partagé)

- Interdit sans accord explicite de l'utilisateur : `checkout`/`switch` de branche, `reset`, `stash`,
  `clean`, `rebase`, suppression de fichiers d'un autre agent, `push`.
- Pas de commit sans demande de l'utilisateur.
- Aucun secret dans les fichiers suivis : `.local/` (mot de passe DB, URL) reste ignoré par git.

## Projet (état au 2026-12-14 23:20)

- Backend FastAPI + PostgreSQL 17 (embarqué via `.local/pg.py`, port 55879, base `suite_test`).
- Multi-tenant : clés API `X-API-Key` (hash SHA-256), Row Level Security sur `suite.org`.
- Modules : `coverage`, `economics`, `contracts` + routes communes `jobs` / `events`.
- Tests : `uv run pytest` avec `TEST_DATABASE_URL` pointant vers une base finissant par `_test`.
