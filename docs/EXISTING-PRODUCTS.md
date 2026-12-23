# Les six produits AIS et leurs garanties

État du code examiné le 20 décembre 2026 pour T74. Les six parcours ci-dessous existent dans le dépôt. La présence d’une route établit son contrat déclaré. La section de reproduction distingue les contrôles exécutés ici des [essais antérieurs T72](../research/validation/t72-c2/report.md). Les [modules historiques](products.md) restent accessibles séparément.

## Contrats partagés

Les routes sont relatives à `/v1`. Consulter [OpenAPI](../schemas/openapi.json), les clients [Python](../sdk/python/ais_client/__init__.py) et [TypeScript](../sdk/typescript/src/index.ts), puis le [catalogue MCP](../sdk/python/ais_client/mcp.py). Les méthodes indiquées sont celles de `Client`. Pour connaître les outils accessibles à une identité, consulter `GET /capabilities` puis `tools/list` avec sa clé.

Verify et Audit réutilisent [les missions](../backend/missions.py), [les contrats](../backend/modules/agent_contract.py) et [la certification](../backend/modules/certification.py). La [façade commune](../backend/modules/assurance.py) sépare les identifiants des missions historiques. Les opérations suivantes existent sous les deux préfixes `/verify` et `/audit`.

| Opération REST | Outil MCP, avec P égal à verify ou audit | Méthode du SDK |
| --- | --- | --- |
| `POST /prepare`, puis `POST /observe` | `ais_P_prepare`, `ais_P_observe` | `prepare`, `observe` |
| `GET /{id}/status` | `ais_verify_status` ou `ais_audit_progress` | `status` |
| `POST /{id}/finalize`, puis `POST /{id}/certificate` | `ais_P_finalize`, `ais_P_certificate` | `finalize`, `certificate` |
| `POST /{id}/check` | `ais_verify_check` ou `ais_audit_check` | `check` |
| `POST /{id}/revoke` | Révocation via API ou SDK | `revoke` |

Les deux nouveaux outils `check` prennent `job_id` et `certificate`, l’enveloppe DSSE intacte. Le gestionnaire peut comparer cette enveloppe à l’état courant. Un échec de vérification peut produire une erreur. En cas de succès, lire `current_validity` (`current`, `revoked`, `unknown`, `inconsistent`), la décision et son périmètre séparément. Un refus signé peut rester valide. La [vérification hors ligne](certification.md) seule ne donne pas l’état présent de révocation.

## Verify

**Usage.** Un responsable de livraison fige les artefacts ou les identifiants de résultats ouverts, la révision, le critère, les éléments critiques et l’observateur. Ce dernier remonte ses constats. Le gestionnaire peut repérer une omission ou une contradiction avant clôture. Les obligations sont définies à la préparation. Le mode solo exige un choix explicite et sa [séparation](observer-separation.md) est déclarée.

**Parcours.** Les deux SDK exposent `verify`. [Coverage](../backend/engines/coverage.py) mesure les résultats et [le contrat](../backend/engines/contract.py) évalue les contraintes. Pour une action, [runtime](../backend/modules/runtime.py) expose `POST /verify/runtime/{job}/observe` et `GET /verify/runtime/{job}/status?item=…`, outils `ais_verify_runtime_observe` et `ais_verify_runtime_status`, méthodes `runtime_observe` et `runtime_status` ou `runtimeObserve` et `runtimeStatus`.

**Portée.** La [décision agrégée](../backend/engines/trust.py) est exposée comme `accept`, `reject` ou `pending`. Pour distinguer un travail partiel, une violation critique et une preuve insuffisante, consulter le détail des contrôles. Un effet inconnu après envoi exige un rapprochement avant toute nouvelle tentative. Le contrôle préalable et le rapprochement du connecteur restent internes et supposent un fournisseur coopératif. Les [traces temporelles](../tests/api/test_verify_runtime.py), [scénarios de concurrence](../tests/independent/test_t72_c2_verify.py) et [certificats](../tests/independent/test_t72_c2_certificates.py) couvrent des cas délimités. Comparer les omissions détectées et les reprises ambiguës avec une vérification des mêmes artefacts et des mêmes reçus fournisseur.

## Audit

**Usage.** Une équipe qualité préengage la population, le consentement, les strates éventuelles et le risque avant le tirage. Les éléments critiques exigent toujours une preuve individuelle. [Le moteur statistique](../backend/engines/audit.py) applique une séquence de confiance sur population finie. [Le suivi](../backend/sampling.py) s’arrête au premier verdict manquant dans l’ordre engagé. [Le registre](../backend/audit_family.py) débite le risque par tirage.

**Parcours.** Python `audit_campaign`, TypeScript `auditCampaign`. Après préparation, appeler `POST /audit/{id}/start`, `ais_audit_start` ou `start`. Reprendre par le statut du même identifiant. Le [plan conditionnel de réévaluation](../backend/modules/analysis.py) utilise `POST /audit/reevaluation-plan` puis `GET /audit/reevaluation-plan/{id}`, outils `ais_audit_reevaluation_plan` et `ais_audit_reevaluation_result`, méthodes `reevaluation_plan` et `reevaluation_result` ou `reevaluationPlan` et `reevaluationResult`.

**Portée.** La [démonstration et ses hypothèses](../research/r3/README.md) exigent des étiquettes fixes et un ordre aléatoire sans remise. Les [oracles](../tests/independent/test_sampling_oracle.py) et [préfixes stratifiés](../tests/independent/test_t72_c2_sampling.py) distinguent preuve exacte et certification statistique. Le plan de réévaluation ne certifie aucune observation. L’équivalence sémantique de lots renommés demeure ouverte. La [comparaison de versions](qualification.md) relève d’une bibliothèque interne. Mesurer le coût et le nombre de contrôles à risque comparable selon le [protocole économique](../research/commercial/audit-cost/PROTOCOL.md).

**Extensions en cours d’intégration.** [Recheck et Pulse](../backend/modules/pulse.py) réutilisent les droits Audit. Le premier expose `POST /audit/recheck`, `ais_audit_recheck` et `recheck` dans les deux SDK. Pulse expose des sessions sous `/audit/pulse`, des outils `ais_audit_pulse_*` et le client `pulse`. La comparaison descriptive des sessions reste distincte de la qualification statistique préengagée. Ces extensions sortent de la sélection de tests ci-dessous.

## Transfer

**Usage.** Un agent repreneur importe un manifeste et réutilise les seules branches encore admissibles. [Le moteur](../backend/engines/transfers.py) vérifie le graphe, recalcule les tâches prêtes et propage les invalidations aux descendants. [Le service](../backend/modules/transfer.py) vérifie les octets fournis, les versions déterministes et les sources de Knowledge Expiration.

**Parcours.** `POST /transfers/validate`, `/transfers/export`, `/transfers/import`, `/transfers/{id}/revalidate` et `GET /transfers/{id}`. Outils `ais_validate_transfer`, `ais_export_transfer`, `ais_import_transfer`, `ais_revalidate_transfer`. Les SDK utilisent `transfers.validate`, `export`, `import_` en Python ou `import` en TypeScript, `get` et `revalidate`. La [capture](../integrations/transfer/capture.py), la [sélection des preuves](../integrations/transfer/evidence.py) et la [reprise](../integrations/transfer/resume.py) sont des intégrations Python.

**Portée.** Un manifeste déclaré ne justifie aucune réutilisation à lui seul. Le consommateur doit vérifier les droits et les parents observés. Les effets externes exigent un traitement manuel. Voir [le test des combinaisons de droits](../tests/independent/test_t72_c2_transfer.py) et [le contrôle des octets exécutés](../tests/api/test_transfer_resume.py). Comparer octets transférés, appels et temps de reprise à un cache et à un checkpoint disposant des mêmes preuves. Le gain en tokens sur modèles réels reste à mesurer.

## Sync

**Usage.** Une équipe distribue les tâches, réserve les ressources et reprend le travail après expiration d’un bail. [Le service](../backend/modules/sync.py) sérialise les commandes identiques et conserve les reçus. Une reprise conserve le même `request_id` et la même charge. Chaque renouvellement de réservation remplace les époques à présenter à la libération.

**Parcours.** `POST /sync` reçoit notamment `create_workspace`, `send_message`, `ack`, `claim_task`, `heartbeat`, `release_task`, `reserve` et `release`. Lire les suffixes `inbox`, `members`, `tasks`, `messages` et `reservations` par `GET /sync/{workspace}/…`. Les SDK proposent `sync` et les lectures dédiées dont `sync_inbox` ou `syncInbox`. Outils généraux `ais_sync_claim_task`, `ais_sync_heartbeat`, `ais_sync_reserve`, `ais_sync_release`. Le [serveur d’équipe](../integrations/agent_team/server.py) complète ce parcours avec `team_inbox`, `team_ack`, `team_handoff` et `team_resume`.

**Portée.** Un accusé confirme la lecture. La revue exige un verdict distinct. Un bail protège la soumission dans AIS et ne garantit aucune exécution externe unique. Voir [le guide](agent-team.md), [l’expiration pendant une attente](../tests/independent/test_sync_fencing.py) et [les reprises concurrentes](../tests/independent/test_t72_c2_sync.py). Mesurer conflits, délais d’acquittement et coût des reprises à volume de travail égal. La tolérance aux partitions entre plusieurs bases reste à qualifier.

## Independence

**Usage.** Un évaluateur identifie les confirmations issues de la même origine. [Le moteur](../backend/engines/independence.py) développe les ascendances et écarte les dossiers incomplets ou affectés avant sélection. Une sélection disjointe fournit une borne inférieure. Un ensemble touchant chaque preuve admissible donne une borne supérieure. [La recherche bornée](../research/independence/cover.md) peut les resserrer.

**Parcours.** [Service d’analyse](../backend/modules/analysis.py), `POST /independence/analyze`, `GET /independence/{id}`, outils `ais_independence_analyze` et `ais_independence_result`, Python `analyze_independence` et `independence_result`, TypeScript `analyzeIndependence` et `independenceResult`.

**Portée.** Inspecter `shared`, `unknown`, `affected`, `selected`, `lower` et `upper`. L’optimalité porte sur les origines déclarées. Une dépendance cachée peut invalider toute interprétation probabiliste. Aucun certificat signé distinct n’est émis par ces deux routes. Comparer sélection et écart à [l’énumération](../tests/independent/test_independence.py) et au [modèle CP-SAT indépendant](../tests/independent/test_t72_c2_engines.py). Mesurer les confirmations redondantes évitées avec les mêmes informations de provenance.

## Topology

**Usage.** Un planificateur minimise le coût entier puis la durée, sous budget, échéance, précédences et capacité unitaire par agent. [Le moteur](../backend/engines/topology.py) combine énumération réduite, heuristiques et CP-SAT. La coupe minimale de risque sur graphe fixe relève d’un calcul séparé.

**Parcours.** [Service d’analyse](../backend/modules/analysis.py), `POST /topology/solve`, `POST /topology/fixed-risk`, `GET /topology/{id}`, outils `ais_topology_solve`, `ais_topology_fixed_risk`, `ais_topology_result`. Python `solve_topology`, `fixed_risk`, `topology_result`. TypeScript `solveTopology`, `fixedRisk`, `topologyResult`. La frontière `pareto` reste disponible côté serveur Python.

**Amélioration T74.** Pour chaque groupe G d’agents admissibles rencontré et pour le groupe complet, additionner les durées minimales des tâches dont toutes les options appartiennent à G. En T unités de temps, ces agents fournissent au plus |G| × T unités de travail. Le plafond de la somme divisée par |G| borne donc la durée par le bas. Prendre le maximum avec le chemin critique conserve la borne antérieure. Les groupes qui ne figurent dans aucune liste d’options peuvent encore masquer une contrainte plus forte.

Sur [le témoin de cinq tâches](../tests/independent/test_schedule_bounds.py), les deux spécialistes doivent fournir 12 unités à eux seuls. La borne passe de 5 à 6 et rejoint l’optimum de [l’énumération](../tests/independent/test_topology.py). Sur les 160 cas synthétiques de graine 5700, trois bornes augmentent, les autres restent identiques. Aucun délai supplémentaire n’est exclu sur cet échantillon. Ce constat ne mesure aucun gain de vitesse.

**Portée.** Seul `optimal` établit l’optimum du modèle. La planification ne réserve aucune ressource Sync. Les [hypothèses de risque](analysis-capabilities.md) et [l’oracle conjoint](../tests/independent/test_fixed_risk_joint.py) concernent des marges sur un même graphe déclaré. Une politique de replanification sous incertitude et ses gains empiriques restent à qualifier.

## Reproduction ciblée

Depuis la racine, dans l’environnement Python du projet avec OR-Tools, lancer la sélection suivante. Les 60 cas ont réussi localement avec trois avertissements de dépréciation SWIG. Les nouveaux tests MCP utilisent un transport HTTP simulé. Cette sélection ne rejoue ni PostgreSQL, ni les clients TypeScript, ni une campagne fournisseur.

```powershell
python -m pytest -p no:cacheprovider `
  sdk/python/tests/test_client.py `
  tests/independent/test_schedule_bounds.py tests/independent/test_topology.py `
  tests/independent/test_t72_c2_engines.py::test_integer_frontiers_every_deadline_and_real_short_stops `
  tests/independent/test_t72_c2_engines.py::test_max_schedule_and_actual_timeout_fallback `
  tests/independent/test_independence.py tests/independent/test_fixed_risk.py `
  tests/independent/test_fixed_risk_joint.py tests/test_r15_audit.py `
  tests/independent/test_sampling_oracle.py tests/independent/test_t72_c2_sampling.py `
  tests/api/test_transfer_evidence.py::test_selection_known_reference
```
