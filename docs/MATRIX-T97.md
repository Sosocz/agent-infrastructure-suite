# Matrice T97 : 22 concepts et 31 capacités

Page produite par `python -m scripts.t97_matrix`. La [matrice T88](MASTER-MATRIX.md) reste l’état précédent. Le niveau décrit le périmètre prouvé par la ligne, pas l’ambition complète du concept.

Échelle : 0 absent, 1 spécification, 2 prototype, 3 implémentation complète, 4 intégration à AIS, 5 validation expérimentale reproductible, 6 qualification sécurité, performance et résilience, 7 missions externes représentatives, 8 aptitude commerciale.

Aucune ligne ne dépasse 5. Il manque une revue de sécurité indépendante, une charge prolongée et des missions externes.

## Concepts

9 au niveau 5, 12 au niveau 4, 1 au niveau 2.

| Élément | Niveau | État avant → après | Preuves | Travail restant |
|---|---|---|---|---|
| 01 Verify avancé | 4 | partiel → partiel | [test_c3_recovery.py](../tests/api/test_c3_recovery.py) | Tester l’attestation d’effet d’un fournisseur coopératif et le mode inconnu. |
| 02 Recheck | 4 | terminé → terminé | [test_recheck.py](../tests/test_recheck.py), [test_t75_signal.py](../tests/api/test_t75_signal.py) | Mesurer la réévaluation sur un flux terrain avec révisions. |
| 03 Signal | 5 | partiel → partiel | [t86-signal-v2-perf.json](../research/program/results/t86-signal-v2-perf.json), [test_t75_signal.py](../tests/api/test_t75_signal.py) | Qualifier Signal v2 en montée, en RLS et sous forte charge. |
| 04 Preview | 4 | terminé → terminé | [test_preview_api.py](../tests/api/test_preview_api.py), [test_t79_client.py](../tests/api/test_t79_client.py), [t77-preview-perf.json](../research/program/results/t77-preview-perf.json) | Comparer les verdicts à des opérations déclarées par un fournisseur coopératif. |
| 05 Web de conclusions corrigibles | 5 | terminé → terminé | [conclusion-web-t92.json](../research/program/results/conclusion-web-t92.json), [test_conclusion_web_api.py](../tests/api/test_conclusion_web_api.py), [test_conclusion_web.py](../tests/independent/test_conclusion_web.py) | Mesurer au-delà de 10 000 conclusions et sur des révisions réelles. |
| 06 Contrat d'observation | 4 | terminé → terminé | [test_observation_api.py](../tests/api/test_observation_api.py), [test_observation.py](../tests/independent/test_observation.py), [T77-STATUS.md](../docs/T77-STATUS.md) | Éprouver les contrats sur hypothèses et budgets observés. |
| 07 Réseau mondial de connaissances | 5 | partiel → partiel | [federation-t94.json](../research/program/results/federation-t94.json), [test_federation_api.py](../tests/api/test_federation_api.py), [test_federation.py](../tests/independent/test_federation.py) | Piloter entre deux organisations réelles sur deux réseaux. |
| 08 Production d'informations | 4 | partiel → partiel | [test_observation_requests.py](../tests/api/test_observation_requests.py), [test_observation.py](../tests/independent/test_observation.py), [T84-C1.md](../docs/T84-C1.md) | Qualifier demande, collecte et validation indépendante de la mesure. |
| 09 Mutualisation des observations | 4 | terminé → terminé | [test_t77_pool.py](../tests/api/test_t77_pool.py), [T77-STATUS.md](../docs/T77-STATUS.md) | Mesurer la valeur du pooling consensuel sur des cohortes comparables. |
| 10 Compression des connaissances | 5 | partiel → partiel | [context-t95.json](../research/program/results/context-t95.json), [test_t94_clients.py](../tests/api/test_t94_clients.py), [test_computation.py](../tests/independent/test_computation.py) | Mesurer le succès des missions et le coût total avec un modèle réel. |
| 11 Calcul collectif | 5 | partiel → partiel | [computation-t88.json](../research/program/results/computation-t88.json), [test_computation.py](../tests/independent/test_computation.py), [test_computation_compact_api.py](../tests/api/test_computation_compact_api.py) | Étendre le replay exact au-delà de l’arithmétique déclarée. |
| 12 Connaissances privées | 5 | partiel → partiel | [privacy-t97.json](../research/program/results/privacy-t97.json), [test_privacy_api.py](../tests/api/test_privacy_api.py), [test_privacy.py](../tests/independent/test_privacy.py) | Étudier l’agrégation sans hôte de confiance. |
| 13 DNS agentique | 4 | partiel → partiel | [test_discovery.py](../tests/api/test_discovery.py), [test_t83_registry.py](../tests/api/test_t83_registry.py), [test_reservation_flow.py](../tests/api/test_reservation_flow.py) | Qualifier fédération, annonces révoquées et observation de disponibilité. |
| 14 TCP de l'attention | 4 | partiel → partiel | [test_attention.py](../tests/api/test_attention.py), [t78-perf.json](../research/program/results/t78-perf.json) | Mesurer la famine et les rafales aux fenêtres avec des agents réels. |
| 15 CDN agentique | 5 | partiel → partiel | [replicas-t96.json](../research/program/results/replicas-t96.json), [test_replicas.py](../tests/test_replicas.py), [test_t82_cache.py](../tests/api/test_t82_cache.py) | Mesurer entre régions réelles. |
| 16 OS agentique | 5 | partiel → partiel | [t82-flow-v2-perf.json](../research/program/results/t82-flow-v2-perf.json), [test_flow_kernel.py](../tests/test_flow_kernel.py), [test_flow_api.py](../tests/api/test_flow_api.py) | Qualifier Flow distribué avec visibilité cohérente en cas de partition. |
| 17 Virtualisation agentique | 4 | partiel → partiel | [test_flow_kernel.py](../tests/test_flow_kernel.py), [test_flow_api.py](../tests/api/test_flow_api.py), [test_t82_typescript.py](../tests/api/test_t82_typescript.py) | Qualifier confinement d’exécution et transfert d’état sous enveloppe Flow. |
| 18 Cycle de vie des ressources | 4 | partiel → partiel | [test_lifecycle.py](../tests/test_lifecycle.py), [test_lifecycle_integration_c3.py](../tests/api/test_lifecycle_integration_c3.py) | Intégrer un inventaire authentifié au contrôle des ressources. |
| 19 Rejeu des missions | 4 | terminé → terminé | [test_replay.py](../tests/api/test_replay.py), [test_t75_pulse_verify.py](../tests/api/test_t75_pulse_verify.py) | Tester le replay après arrêt et divergence fournisseur dans un parcours complet. |
| 20 Échanges multilatéraux | 4 | partiel → partiel | [test_exchange_engine.py](../tests/test_exchange_engine.py), [test_exchange.py](../tests/api/test_exchange.py), [test_t82_typescript.py](../tests/api/test_t82_typescript.py) | Valider les échanges en équipe réelle avec mesure du coût et délais. |
| 21 Autonomie graduée | 5 | partiel → partiel | [autonomy-t93.json](../research/program/results/autonomy-t93.json), [test_autonomy_api.py](../tests/api/test_autonomy_api.py), [test_autonomy.py](../tests/independent/test_autonomy.py) | Piloter avec un exécuteur réel et des résultats observés. |
| 22 Interopérabilité latente | 2 | expérimental → expérimental | [t81-latent-v2.json](../research/program/results/t81-latent-v2.json), [T81-C1.md](../docs/T81-C1.md), [latent-v3.md](../research/program/latent-v3.md) | Éprouver une tâche informationnelle préenregistrée sans bloquer Transfer. |

## Capacités

7 au niveau 5, 24 au niveau 4.

| Élément | Niveau | État avant → après | Preuves | Travail restant |
|---|---|---|---|---|
| 1 Coverage | 4 | terminé → terminé | [test_math.py](../tests/test_math.py) | Ajouter un cas de couverture sur preuves de terrain. |
| 2 Contract | 4 | terminé → terminé | [test_math.py](../tests/test_math.py), [test_policy.py](../tests/api/test_policy.py) | Vérifier la réparation d’obligations sur trace d’exécuteur coopératif. |
| 3 Economics | 4 | partiel → partiel | [test_math.py](../tests/test_math.py), [test_sdk_products.py](../tests/api/test_sdk_products.py) | Rapprocher relevés externes, charges tardives et corrections. |
| 4 FailureBank | 4 | terminé → terminé | [test_r1_routes.py](../tests/api/test_r1_routes.py), [test_pulse_anytime.py](../tests/test_pulse_anytime.py), [test_modules.py](../tests/api/test_modules.py) | Mesurer la représentativité des comparaisons de cohortes. |
| 5 Transfer | 4 | partiel → partiel | [test_capture.py](../tests/api/test_capture.py), [test_transfer_evidence.py](../tests/api/test_transfer_evidence.py), [README.md](../research/commercial/t70/README.md) | Étendre la reprise attestée au-delà de l’indexeur clos. |
| 6 Dataset Passport | 4 | terminé → terminé | [test_modules.py](../tests/api/test_modules.py), [test_secondary_properties.py](../tests/test_secondary_properties.py) | Qualifier les attestations de droits et de provenance distinctes. |
| 7 Experiment Vault | 4 | partiel → partiel | [test_modules.py](../tests/api/test_modules.py), [test_secondary_properties.py](../tests/test_secondary_properties.py) | Rejouer les environnements exportés et quantifier la variabilité. |
| 8 Knowledge Expiration | 4 | terminé → terminé | [test_conclusion_web_api.py](../tests/api/test_conclusion_web_api.py), [test_expiration_history.py](../tests/api/test_expiration_history.py), [test_secondary_properties.py](../tests/test_secondary_properties.py) | Mesurer la fraîcheur sur sources corrigées, les observations restent déclarées. |
| 9 Execution Passport | 4 | partiel → partiel | [test_verify_runtime.py](../tests/api/test_verify_runtime.py), [test_signed.py](../tests/api/test_signed.py), [test_t72_provider.py](../tests/api/test_t72_provider.py) | Vérifier les reçus indépendants d’un fournisseur coopératif. |
| 10 Topology | 5 | partiel → partiel | [topology-local-t90.json](../research/program/results/topology-local-t90.json), [test_topology.py](../tests/independent/test_topology.py), [t66.md](../research/validation/t66.md) | Valider le plan sur des latences et coûts observés. |
| 11 Independence | 5 | partiel → partiel | [independence-local-t91.json](../research/program/results/independence-local-t91.json), [test_cover.py](../tests/independent/test_cover.py), [README.md](../research/commercial/t70/README.md) | Tester des sources à causes communes documentées. |
| 12 Error Propagation | 4 | partiel → partiel | [test_capture.py](../tests/api/test_capture.py), [test_analysis.py](../tests/api/test_analysis.py) | Distinguer propagation de structure et corrélation empirique. |
| 13 Context Loss | 4 | partiel → partiel | [test_t94_clients.py](../tests/api/test_t94_clients.py), [test_transfer_evidence.py](../tests/api/test_transfer_evidence.py), [c3-continuity.md](../research/validation/c3-continuity.md) | Mesurer les obligations perdues lors d’une reprise inter-modèle. |
| 14 Deduplication | 4 | terminé → terminé | [test_release_v6.py](../tests/independent/test_release_v6.py), [test_math.py](../tests/test_math.py) | Tester l’idempotence de bout en bout avec une issue de transaction ambiguë. |
| 15 Temporal Verification | 4 | partiel → partiel | [test_verify_runtime.py](../tests/api/test_verify_runtime.py), [test_runtime_v6.py](../tests/independent/test_runtime_v6.py), [test_t72_provider.py](../tests/api/test_t72_provider.py) | Tester la prévention à la frontière d’un exécuteur coopératif. |
| 16 Memory Contradiction | 4 | partiel → partiel | [test_conclusion_web_api.py](../tests/api/test_conclusion_web_api.py), [test_federation_api.py](../tests/api/test_federation_api.py), [test_expiration_history.py](../tests/api/test_expiration_history.py) | Qualifier la réconciliation multisource au-delà de la correction par flux. |
| 17 Uncertainty | 5 | partiel → partiel | [privacy-t97.json](../research/program/results/privacy-t97.json), [test_r15_audit.py](../tests/test_r15_audit.py), [test_sampling_oracle.py](../tests/independent/test_sampling_oracle.py) | Vérifier les hypothèses de risque séparément par protocole. |
| 18 Conflict | 4 | partiel → partiel | [test_sync_team.py](../tests/api/test_sync_team.py), [test_sync_fencing.py](../tests/independent/test_sync_fencing.py), [test_agent_team_continuity.py](../tests/api/test_agent_team_continuity.py) | Tester les conflits de sortie et la reprise de bail concurrente. |
| 19 Forecast | 5 | partiel → partiel | [pulse-prediction-t86.json](../research/program/results/pulse-prediction-t86.json), [test_pulse_prediction_api.py](../tests/api/test_pulse_prediction_api.py), [pulse-prediction-t86.json](../research/program/results/pulse-prediction-t86.json) | Valider hors échantillon sur des missions réelles et révisions. |
| 20 Reversibility | 4 | partiel → partiel | [test_verify_runtime.py](../tests/api/test_verify_runtime.py), [test_c3_effect_boundary.py](../tests/api/test_c3_effect_boundary.py) | Piloter les compensations explicites d’un fournisseur coopératif. |
| 21 Dependency | 4 | partiel → partiel | [test_capture.py](../tests/api/test_capture.py), [test_sync.py](../tests/api/test_sync.py), [test_topology.py](../tests/independent/test_topology.py) | Qualifier des dépendances incomplètes avec des cas connus. |
| 22 Consensus | 4 | partiel → partiel | [test_sync_team.py](../tests/api/test_sync_team.py), [test_tenant_transactions.py](../tests/independent/test_tenant_transactions.py) | Consolider la décision commune sous partition et reconnexion. |
| 23 Counterfactual | 4 | absent → partiel | [test_counterfactual_api.py](../tests/api/test_counterfactual_api.py), [test_counterfactual.py](../tests/independent/test_counterfactual.py), [test_observation.py](../tests/independent/test_observation.py) | Comparer à une intervention réelle. |
| 24 Resource Allocation | 5 | partiel → partiel | [allocation-t85.json](../research/program/results/allocation-t85.json), [test_exchange.py](../tests/api/test_exchange.py), [test_allocation_api.py](../tests/api/test_allocation_api.py) | Comparer allocations déclarées à l’usage et aux délais observés. |
| 25 Budget Optimization | 5 | partiel → partiel | [psychometrics-t87.json](../research/program/results/psychometrics-t87.json), [test_psychometrics_api.py](../tests/api/test_psychometrics_api.py), [psychometrics-t87.json](../research/program/results/psychometrics-t87.json) | Tester le plan borné avec coûts et limites observés. |
| 26 Permission Proof | 4 | partiel → partiel | [test_autonomy_api.py](../tests/api/test_autonomy_api.py), [test_t79_client.py](../tests/api/test_t79_client.py), [T79-STATUS.md](../docs/T79-STATUS.md) | Exiger un contrôle côté exécuteur et mesurer l’effet d’une révocation. |
| 27 Drift | 4 | partiel → partiel | [test_pulse_anytime.py](../tests/test_pulse_anytime.py), [c2-flow-v2.md](../research/validation/c2-flow-v2.md), [test_expiration_history.py](../tests/api/test_expiration_history.py) | Qualifier la dérive sur séries concrètes à risques pré-déclarés. |
| 28 Swarm Verification | 5 | partiel → partiel | [t86-collective.json](../research/program/results/t86-collective.json), [test_quorum.py](../tests/independent/test_quorum.py), [test_campaign.py](../tests/independent/test_campaign.py) | Tester le quorum avec corrélations connues et observateurs indépendants. |
| 29 Trust | 4 | partiel → partiel | [test_federation_api.py](../tests/api/test_federation_api.py), [test_trust.py](../tests/test_trust.py), [test_signed.py](../tests/api/test_signed.py) | Valider séparation et provenance sur une mission à plusieurs opérateurs. |
| 30 Sync | 4 | terminé → terminé | [test_sync_team.py](../tests/api/test_sync_team.py), [test_t83_registry.py](../tests/api/test_t83_registry.py), [T85-STATUS.md](../docs/T85-STATUS.md) | Mesurer disponibilité et conflits sur équipes locales réelles. |
| 31 Supervisor | 4 | terminé → terminé | [agent-supervisor.md](../docs/agent-supervisor.md), [test_agent_supervisor.py](../tests/test_agent_supervisor.py), [test_supervisor_sync.py](../tests/api/test_supervisor_sync.py) | Maintenir Supervisor en pause selon la décision active. |

## Ajouts et mesures de T92 à T97

**05 Web de conclusions corrigibles.** Graphe durable de conclusions, propagation incrémentale, avis signés, historique, agenda de vérification.

Mesure : Verdicts égaux au recalcul complet à chaque correction. 1 200 conclusions : 39 ms en HTTP contre 35 ms pour tout relire en base. Aucun gain de temps établi à cette taille (H3 fausse).

Limite : Une organisation par graphe. La véracité des sources reste déclarée. Un cycle entre conclusions est refusé.

**07 Réseau mondial de connaissances.** Journaux signés par émetteur, confiance par espace de noms, détection de journaux contradictoires, rotation de clé, synchronisation entre installations.

Mesure : 1 000 faits à deux sauts en 0,81 s. Émetteur menteur détecté par les trois nœuds. Usage arrêté 4,05 s après un silence, limite fixée à 4 s.

Limite : Trois processus sur une machine. Un émetteur qui ment de façon constante n’est pas détecté. Pas de découverte automatique des émetteurs.

**10 Compression des connaissances.** Sélection de passages sous budget, passages obligatoires, empreintes, score externe facultatif.

Mesure : À 10 % du volume, le passage utile est conservé dans 68 % des cas avec BM25, 79 % avec MiniLM, 17 % par simple troncature. H2 et H3 fausses.

Limite : Questions construites sur la bibliothèque standard Python. La qualité des réponses d’un grand modèle n’est pas mesurée.

**12 Connaissances privées.** Statistiques bruitées par gaussienne discrète exacte, budget zCDP durable, rejeu sans surcoût.

Mesure : Attaquant le plus informé : 57 à 60 % de réussite avec budget (borne 61 %), 100 % après 200 réponses sans registre. Erreur moyenne d’un comptage à rho 0,1 : 1,7.

Limite : L’hôte voit les totaux exacts. La sensibilité est déclarée. Aucun calcul multipartite.

**15 CDN agentique.** Lecture par empreinte depuis plusieurs copies non fiables, bascule et requête de secours.

Mesure : 800 lectures avec pannes injectées : aucun contenu altéré accepté contre 41 sans contrôle, p99 de 41 ms contre 251 ms, 1,15 requête par lecture.

Limite : Pannes simulées sur une machine. Aucun déploiement régional.

**21 Autonomie graduée.** Niveaux gagnés par preuves séquentielles, permis à usage unique, audit aléatoire, rétrogradation, expiration.

Mesure : Agent exactement au seuil de risque : 4 % de promotions injustifiées, contre 33 % (postérieur à 95 %) et 100 % (30 succès de suite). Agent sûr : coût 2 467 contre 4 000 sous supervision totale.

Limite : Simulation. Sous dérive, la règle des 30 succès coûte moins (3 450 contre 4 650). Le système qui agit doit exiger le permis.

**4 FailureBank.** Intervalles exacts, à taille fixe et valides à tout moment, à côté de Wilson.

Limite : Le registre seul ne révèle pas le taux d’échec. La comparaison dépend du choix de cohorte et des observations.

**8 Knowledge Expiration.** Expiration propagée aux conclusions dépendantes.

Limite : La fraîcheur dépend des versions et dates enregistrées. Une source fraîche peut rester fausse.

**13 Context Loss.** Sélection de contexte mesurée sous budget.

Limite : La suffisance porte sur le catalogue déclaré. Les petites évaluations locales ne couvrent pas la perte sémantique générale.

**16 Memory Contradiction.** Désaccord entre énoncés d’une conclusion et entre émetteurs signalé, sans arbitrage.

Limite : Porte sur des énoncés identifiés par empreinte. Les contradictions de sens restent invisibles.

**23 Counterfactual.** Routes, OpenAPI, SDK et MCP pour l’effet causal sur modèle déclaré et pour les bornes causales.

Limite : Le graphe causal et les hypothèses sont fournis. Aucune découverte causale.

**26 Permission Proof.** Permis d’action à usage unique lié à l’empreinte, avec second approbateur.

Limite : Read-only declared state

**29 Trust.** Confiance explicite par émetteur et espace de noms, preuve de journal contradictoire.

Limite : Le certificat lie des faits observés à une politique et un émetteur. Il ne prouve pas la vérité générale du résultat.

## Correspondance

| Concept | Capacités | Produits | Dépend de |
|---|---|---|---|
| 01 Verify avancé | 9 Execution Passport, 15 Temporal Verification, 20 Reversibility | Verify | aucun |
| 02 Recheck | 8 Knowledge Expiration, 12 Error Propagation, 21 Dependency | Audit | aucun |
| 03 Signal | 8 Knowledge Expiration, 27 Drift | Audit | 02 |
| 04 Preview | 15 Temporal Verification, 26 Permission Proof | Audit, Sync | 16 |
| 05 Web de conclusions corrigibles | 8 Knowledge Expiration, 12 Error Propagation, 16 Memory Contradiction, 21 Dependency | Audit | 02, 03 |
| 06 Contrat d'observation | 1 Coverage, 17 Uncertainty, 25 Budget Optimization | Audit, Topology | aucun |
| 07 Réseau mondial de connaissances | 6 Dataset Passport, 8 Knowledge Expiration, 16 Memory Contradiction, 29 Trust | Transfer, Audit | 03 |
| 08 Production d'informations | 17 Uncertainty, 25 Budget Optimization | Audit, Sync | 06 |
| 09 Mutualisation des observations | 17 Uncertainty, 24 Resource Allocation | Audit | aucun |
| 10 Compression des connaissances | 13 Context Loss, 14 Deduplication | Transfer | aucun |
| 11 Calcul collectif | 14 Deduplication, 28 Swarm Verification | Verify | aucun |
| 12 Connaissances privées | 6 Dataset Passport, 29 Trust | Transfer | 03, 15 |
| 13 DNS agentique | 24 Resource Allocation, 30 Sync | Sync | aucun |
| 14 TCP de l'attention | 18 Conflict, 24 Resource Allocation, 30 Sync | Sync | aucun |
| 15 CDN agentique | 8 Knowledge Expiration, 14 Deduplication | Transfer | 03 |
| 16 OS agentique | 18 Conflict, 25 Budget Optimization, 26 Permission Proof | Sync | aucun |
| 17 Virtualisation agentique | 15 Temporal Verification, 18 Conflict, 26 Permission Proof | Sync | 16 |
| 18 Cycle de vie des ressources | 21 Dependency, 24 Resource Allocation | Sync | aucun |
| 19 Rejeu des missions | 7 Experiment Vault, 23 Counterfactual | Verify, Audit | aucun |
| 20 Échanges multilatéraux | 22 Consensus, 24 Resource Allocation, 30 Sync | Sync | aucun |
| 21 Autonomie graduée | 17 Uncertainty, 26 Permission Proof, 27 Drift, 29 Trust | Audit | aucun |
| 22 Interopérabilité latente | 13 Context Loss | Transfer | aucun |

## Graphe des dépendances

```mermaid
graph LR
  c02["02 Recheck"]
  c03["03 Signal"]
  c04["04 Preview"]
  c05["05 Web de conclusions corrigibles"]
  c06["06 Contrat d'observation"]
  c07["07 Réseau mondial de connaissances"]
  c08["08 Production d'informations"]
  c12["12 Connaissances privées"]
  c15["15 CDN agentique"]
  c16["16 OS agentique"]
  c17["17 Virtualisation agentique"]
  c02 --> c03
  c16 --> c04
  c02 --> c05
  c03 --> c05
  c03 --> c07
  c06 --> c08
  c03 --> c12
  c15 --> c12
  c03 --> c15
  c16 --> c17
```

Une flèche va du concept utilisé vers celui qui l’utilise. Les autres concepts n’utilisent que le socle commun : clés, journal, facturation, Sync.
