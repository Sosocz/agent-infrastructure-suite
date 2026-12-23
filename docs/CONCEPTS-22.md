# Les 22 concepts stratégiques d’AIS

État actuel et niveaux : [MATRIX.md](MATRIX.md). Cette page garde l’analyse initiale.

## Périmètre de la vérification

Les numéros suivent la section 6 de la demande du 20 décembre 2026. Pulse relève du programme distinct de mesure. Chaque ligne indique le composant vérifiable le plus proche, son interface et un test de ce composant. Une brique réutilisable ne suffit pas à qualifier le concept entier. « À construire » signifie qu’aucun service dédié n’a été identifié dans les modules, intégrations et SDK examinés.

Les chemins sont relatifs à la racine. Les routes ont le préfixe `/v1`. Les tests sont sous `tests/`. Pour retrouver les clients, consulter le [SDK Python](../sdk/python/ais_client/__init__.py), les [outils MCP](../sdk/python/ais_client/mcp.py) et le [guide des SDK](sdks.md). La présence d’un test indique sa portée, sans présumer de son exécution. Les résultats reproduits ici concernent les concepts 02 et 05.

## Statut T75

Le statut de chaque concept (livré, prototype, non démontré, écarté), son artefact, son test, un contre-exemple et ce qui manque figurent dans [concepts-t75.json](../research/program/concepts-t75.json), vérifié par [test_t75_concepts.py](../tests/test_t75_concepts.py). Bilan dans la [recette T75](T75-STATUS.md).

## Vérification, actualité et observations

| Concept et problème | Composant, méthode et accès existants | Test ciblé | Limite et expérience à mener |
|---|---|---|---|
| 01 Verify avancé · établir un effet externe | `integrations/verify/cooperative.py` et `recovery.py` maintiennent une tentative incertaine jusqu’au reçu signé. L’intégration Python est distincte de l’observation publique `POST /verify/runtime/{job}/observe` et `ais_verify_runtime_observe`. | `api/test_t72_provider.py`, `api/test_c3_recovery.py` | Fournisseur coopératif local. Mesurer les effets irrésolus et doubles après panne auprès d’un fournisseur autorisé. |
| 02 Recheck · savoir quoi relire avant décision | `backend/engines/recheck.py` combine fraîcheur, versions et DAG. `POST /audit/recheck` utilise l’heure PostgreSQL. | `test_recheck.py` | Analyse déclarative. Il manque le rattachement durable de la décision à des observations indépendantes, les abonnements et la certification. |
| 03 Signal · suivre les changements d’une source | `backend/modules/expiration.py` conserve versions et invalidations. `GET /knowledge/{id}/history`, SDK `KnowledgeExpiration.history`. Sync transporte séparément les messages. | `api/test_expiration_history.py`, `api/test_sync.py` | À construire, abonnement par source avec rattrapage. Mesurer les signaux perdus et le retard après interruption. |
| 04 Preview · comparer une action à ses alternatives | `backend/engines/topology.py` fournit des plans déterministes sous contraintes, via `POST /topology/solve` et `ais_topology_solve`. | `independent/test_topology.py`, `api/test_analysis.py` | Le plan dépend des hypothèses fournies. Confronter la simulation isolée à l’effet constaté, sans déclencher d’action pendant la simulation. |
| 05 Web de conclusions corrigibles · réviser une conclusion réutilisée | `backend/engines/recheck.py`, fonctions `evaluate` et `replay`. Alternatives, exclusions et propagation transitive. Même route que 02 pour une photographie. | `test_recheck.py` | Index local en mémoire. Aucun avis à des consommateurs externes. Vérifier la réception puis la correction effective dans deux outils distincts. |
| 06 Contrat d’observation · réduire le coût de la prochaine vérification | `backend/engines/audit.py`, `reevaluation_plan`, bornes de perte et coût par strate. `POST /audit/reevaluation-plan`, `ais_audit_reevaluation_plan`. | `api/test_reevaluation_plan.py` | Optimisation conditionnelle aux bornes saisies. Comparer coût et risque réalisés à une campagne exhaustive. |
| 07 Réseau mondial de connaissances · retrouver une source exploitable | `backend/engines/knowledge.py`, intervalles bitemporels. `GET /knowledge/{id}/as-of`, SDK `KnowledgeExpiration.as_of`. | `api/test_expiration_history.py` | Registre d’organisation. La résolution interorganisations exige des droits, des licences et un protocole de conflit. Tester les révocations avant réemploi. |
| 08 Production d’informations · demander une mesure absente | `backend/modules/runtime.py` reçoit les observations. `integrations/verify/files.py` observe des fichiers. `GET /verify/runtime/{job}/status`. | `independent/test_file_observer.py`, `api/test_verify_runtime.py` | Découverte et commande de mesures externes à construire. Compter les obligations effectivement résolues par coût engagé. |
| 09 Mutualisation des observations · éviter une acquisition redondante | `backend/engines/independence.py`, origines communes et sélection de preuves disjointes. `POST /independence/analyze`, `ais_independence_analyze`. | `independent/test_independence.py` | L’origine commune ne donne aucun droit de partage. Vérifier compatibilité, consentement et répartition du coût avant de compter une économie. |

## Transport, ressources et coopération

| Concept et problème | Composant, méthode et accès existants | Test ciblé | Limite et expérience à mener |
|---|---|---|---|
| 10 Compression des connaissances · transférer les preuves utiles | `integrations/transfer/evidence.py`, sélection sous budget. `research/collective/checkpoints.py` étudie les paquets. Import par `AgentTransfer.import_` et `ais_import_transfer`. | `independent/test_relay_select.py`, `independent/test_checkpoints.py` | Mesurer octets, tokens et fidélité sur la même mission face au contexte entier et au cache. La sélection seule ne garantit aucune fidélité sémantique. |
| 11 Calcul collectif · réutiliser un résultat intermédiaire | `backend/engines/transfers.py` et `integrations/transfer/resume.py` revalident versions et parents. `POST /transfers/{id}/revalidate`, `AgentTransfer.revalidate`, `ais_revalidate_transfer`. | `api/test_transfer_resume.py`, `api/test_transfer_delta.py` | Registre partagé de calculs et facturation entre participants à construire. Tester la concurrence et les changements de droits. |
| 12 Connaissances privées · limiter la divulgation | `backend/core.py` lie la transaction à l’organisation. `backend/modules/passports.py` vérifie des blocs via `POST /datasets/{id}/verify-block`. | `independent/test_tenant_transactions.py`, `api/test_r1_routes.py` | L’isolation et l’intégrité ne garantissent pas la confidentialité du résultat. Définir un modèle de fuite et un budget de confidentialité avant calcul partagé. |
| 13 DNS agentique · découvrir une capacité accessible | `sdk/python/ais_client/mcp.py` filtre le catalogue par profil. `GET /sync/{workspace}/members` expose les membres du groupe. | `api/test_six_profiles.py`, `api/test_sync_team.py` | Résolution dynamique interdomaines à construire. Mesurer références périmées, usurpées et refusées après révocation. |
| 14 TCP de l’attention · limiter les demandes humaines | `backend/modules/sync.py`, demandes de revue, messages et accusés. `POST /sync`, `GET /sync/{workspace}/inbox`. | `api/test_agent_team.py`, `api/test_sync.py` | Régulation de débit et regroupement à construire. Mesurer attente et demandes critiques manquées. Un accusé ne valide aucune revue. |
| 15 CDN agentique · réutiliser des artefacts intègres | `backend/modules/transfer.py` vérifie les octets à l’import, `POST /transfers/import`. `backend/engines/datasets.py` fournit des empreintes. | `api/test_sdk_products.py`, `api/test_transfer_resume.py` | Aucune réplication géographique établie. Comparer taux de succès du cache, octets et refus après retrait de droits. |
| 16 OS agentique · organiser des missions et ressources | `backend/modules/sync.py` gère tâches et baux. `backend/engines/topology.py` planifie les affectations. Interfaces `POST /sync` et `POST /topology/solve`. | `independent/test_sync_lifecycle_c3.py`, `independent/test_schedule_bounds.py` | Exécution, suspension et reprise de processus isolés à construire. Supervisor reste en pause. |
| 17 Virtualisation agentique · déplacer une mission isolée | `integrations/transfer/capture.py` et `resume.py` capturent et contrôlent les fichiers. `POST /transfers/export`, `ais_export_transfer`. | `api/test_capture_scope.py`, `api/test_transfer_resume.py` | Le manifeste ne capture ni mémoire de processus ni environnement isolé. Tester le confinement et la reproductibilité avant toute exécution. |
| 18 Cycle de vie des ressources · empêcher la réutilisation d’un bail périmé | `backend/modules/sync.py` réserve et libère sous contrôle transactionnel. `GET /sync/{workspace}/reservations`. | `independent/test_sync_fencing.py`, `independent/test_sync_lifecycle_c3.py` | Ressources externes et détection d’orphelins à intégrer. Mesurer les conflits et les faux orphelins sans suppression automatique. |
| 19 Rejeu des missions · vérifier une décision passée | `backend/missions.py` et `backend/history.py` reconstruisent la décision clôturée. `GET /jobs/{id}/replay`. | `api/test_replay.py` | Rejeu du journal. Les effets externes ne sont pas répétés. Ajouter des variantes isolées et attribuer les écarts aux changements de règles. |
| 20 Échanges multilatéraux · réserver les apports d’une coalition | `backend/modules/agent_economics.py` conserve des réservations internes et rapproche les consommations. `GET /economics/jobs/{id}` expose les coûts du travail. | `api/test_c3_economic_reservations.py`, `independent/test_t73_c2_journal.py` | Aucun marché établi. Tester la recherche de cycles et le règlement atomique sur unités fictives, y compris les défaillances partielles. |
| 21 Autonomie graduée · vérifier le droit au moment de l’effet | `integrations/verify/cooperative.py` et `recovery.py` contrôlent l’admission auprès du fournisseur. `backend/engines/topology.py` évalue un risque déclaré via `POST /topology/fixed-risk`. | `api/test_c3_effect_boundary.py`, `independent/test_fixed_risk.py` | La borne de risque ne délègue aucun droit. Mesurer les courses de révocation jusqu’à l’effet et les escalades humaines. |
| 22 Interopérabilité latente · transférer une représentation entre architectures | Archive externe `AIS-bancs-latents-reproductibles.zip`, scripts `ais-latent-synthetic.js`, `ais-latent-digits.py`, `ais-latent-splitview.py`, `ais-latent-causal-probe.py`. | Contrôle CRC des dix entrées réussi. Aucun test AIS d’un pont latent identifié. | Hors service AIS. Reproduire sur poids locaux autorisés, comparer à un canal textuel de même coût et tester hors distribution. Le CRC ne garantit ni l’origine ni la fidélité. |

## Recheck et propagation des corrections

### Contrat de calcul

Une clé de fait désigne une condition sur une source et un périmètre précis. L’appelant conserve la correspondance avec ses pièces, ses règles et ses autorisations. Il faut changer cette clé lorsque la portée change. Les identifiants sont opaques. Les textes sources, adresses et identifiants personnels sont inutiles au calcul.

Exemple pour `POST /v1/audit/recheck` avec une clé manager du produit Audit. Les SDK Python et TypeScript utilisent `client.recheck(payload)` et l’outil MCP se nomme `ais_audit_recheck`. Le serveur lit son horloge. Les dates fixes servent aussi au rejeu local.

```json
{
  "facts": {
    "stock": {"version":"v1","observed_at":"2026-12-19T10:00:00Z","ttl_seconds":60,"present":true},
    "zone": {"version":"v3","observed_at":"2026-12-19T10:00:00Z","ttl_seconds":120,"present":false,"coverage_complete":true}
  },
  "claims": {
    "livrer": {"supports":[["stock"]],"excludes":["zone"]},
    "acheter": {"supports":[["livrer"]]}
  }
}
```

Avec `evaluate(RecheckInput.model_validate(payload), now)` à 10 h 01 UTC ce jour-là, `stock` est `expired`, `zone` est `absent`, les deux conclusions valent `recheck` et seule la condition `stock` figure dans `revalidate`. La route ajoute `evaluated_at`. Une nouvelle consultation peut changer le résultat.

- Les observations sont valables à partir de leur horodatage inclus et jusqu’au TTL exclu. Une version courante fournie et différente impose une relecture. Sans `current_version`, le calcul ne dispose que de la version déclarée. Une date future, une péremption, un retrait ou une couverture insuffisante ne démontrent jamais une absence.
- Une liste interne de `supports` exige tous ses membres. Une seule alternative entièrement étayée suffit. Une exclusion présente ou la réfutation de chaque alternative donne `contradicted`. Les exclusions doivent être des faits explicitement absents avec `coverage_complete=true` pour permettre `supported`. L’incertitude résiduelle donne `recheck`.
- `affected` dans une photographie regroupe les règles dont au moins une condition directe est insatisfaite ou incertaine, puis leurs descendants. Une alternative peut les sauver. `revalidate` inventorie les faits incertains, y compris sur une branche facultative. Ce n’est pas un ensemble minimal d’acquisitions.
- Le schéma refuse les cycles, noms ambigus, références inconnues et champs en surplus. Limites par requête de 2 048 faits, 1 024 règles, 8 192 références, 16 alternatives par règle et 32 membres par alternative ou liste d’exclusions. Une erreur de validation entraîne HTTP 422.
- `scope=declared_dependencies_only` et `can_execute=false` sont invariants. Une exception omise, une fausse déclaration de couverture ou une source modifiée après observation peuvent rendre une conclusion inapplicable. Vérifier les droits, la règle et l’effet séparément.

### Lecture incrémentale et résultats

La fonction Python `replay(spec, now, events)` consomme des couples horodatage avec fuseau et dictionnaire de mises à jour `Fact`. Les instants sont non décroissants. Un lot vide permet d’évaluer les expirations. Le graphe reste fixe. Pour une nouvelle règle ou une nouvelle source, reconstruire le profil. Le moteur conserve un index inverse des occurrences positives et négatives, puis utilise `transfers.descendants` et `transfers.order`. Pendant un rejeu, `affected` désigne le cône des faits dont **l’état calculé** a changé depuis le lot précédent.

Justification par induction sur l’ordre topologique. Un nœud hors du cône ne lit aucun fait modifié et ses parents n’ont pas changé de verdict. Sa règle inchangée conserve donc son résultat. Dans le cône, chaque parent a déjà sa valeur courante au moment de l’évaluation. Cet argument suppose des dépendances exhaustives, des règles déterministes et un graphe sans cycle. Une condition partagée par toutes les règles peut imposer une réévaluation complète.

Exécuter `python -m pytest -p no:cacheprovider tests/test_recheck.py` à la racine. Les 24 cas locaux passent, dont une table indépendante sur 81 affectations ternaires, une chaîne de 1 024 conclusions et le scénario produit/région de `AIS-Web-conclusions-corrigibles.md`.

| Scénario de 120 conclusions et 8 événements | Évaluations de règles après initialisation | Écarts sur 960 verdicts |
|---|---:|---:|
| Recalcul intégral de référence | 960 | 0 |
| Index classique du script reçu `ais-rejeu-conclusions.py`, réexécuté | 34 | 0 |
| Suivi des seules citations dans ce script | 21 | 15 |
| Rejeu AIS comparé aux résultats attendus indépendants | 34 | 0 |

Le nombre d’évaluations par lot AIS vaut 1, 10, 1, 1, 10, 0, 1, 10. Les lectures des horloges, la construction de l’index, le parcours du graphe, les tris et les copies du résultat ne sont pas comptés. Le moteur relit tous les états de fraîcheur par lot. Aucune accélération en temps réel ni supériorité sur l’index classique n’est établie.

## Repères techniques

Les [références AIS](references.md) regroupent les travaux sur validité, ordonnancement, intégrité et répétitions. Les [contrats d’analyse](analysis-capabilities.md) détaillent les hypothèses des solveurs et les [travaux collectifs](../research/collective/README.md) celles des quorums et du budget de contexte. Les [contrats d’exécution](t72-execution.md) couvrent le reçu fournisseur et la reprise. Pour les concepts 02 et 05, la note reçue renvoie à la maintenance de vérité de Doyle, à la maintenance incrémentale de vues de Gupta et coll. et à W3C PROV-O. La mise en œuvre réutilise la bibliothèque standard Python, Pydantic et les moteurs AIS. Elle n’implémente ni Datalog récursif ni protocole de réplication.
