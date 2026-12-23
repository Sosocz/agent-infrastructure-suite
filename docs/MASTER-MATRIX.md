# Matrice de finalisation du MASTER ENGINEERING V2

État au lot T88. La version suivante est [MATRIX-T97.md](MATRIX-T97.md).

T85 archivé et qualifié. T86 à T88 ciblés sur serveur local.

Les statuts portent sur le périmètre démontré par les preuves de la ligne. Les comptes producteurs et observateurs restent distincts selon les règles de chaque produit.

- **Terminé** · Périmètre local documenté disponible et testé.
- **Partiel** · Chemin opérationnel avec critères du MASTER encore ouverts.
- **Absent** · Aucun moteur qualifié pour la fonction visée.
- **Expérimental** · Hypothèse ou bénéfice produit non établi.

## Six produits

1 terminé · 5 partiel

| Élément | État | Responsable | Preuves | Travail restant |
| --- | --- | --- | --- | --- |
| verify | partiel | Claude | [test_verify_runtime.py](../tests/api/test_verify_runtime.py), [test_t75_pulse_verify.py](../tests/api/test_t75_pulse_verify.py) | Qualifier un fournisseur coopératif isolé et mesurer la part d’effets inconnus. |
| audit | partiel | Codex1 | [test_t86_sdk.py](../tests/api/test_t86_sdk.py) | Valider un parcours d’audit complet avec observations et mesure de coût terrain. |
| transfers | partiel | Claude | [test_transfer_resume.py](../tests/api/test_transfer_resume.py), [test_transfer_evidence.py](../tests/api/test_transfer_evidence.py) | Prouver la reprise inter-modèle d’une mission avec contrôles observables. |
| sync | terminé | Codex3 | [test_sync_team.py](../tests/api/test_sync_team.py), [test_exchange.py](../tests/api/test_exchange.py), [T85-STATUS.md](../docs/T85-STATUS.md) | Passer la recette multi-agents en cas de perte réseau et de révocation. |
| independence | partiel | Codex2 | [test_independence_oracle.py](../tests/independent/test_independence_oracle.py) | Qualifier les causes communes sur cohortes indépendamment documentées. |
| topology | partiel | Codex2 | [test_schedule_bounds.py](../tests/independent/test_schedule_bounds.py), [test_topology.py](../tests/independent/test_topology.py) | Comparer les plans aux temps, coûts et échecs observés en missions répétées. |

## Huit modules historiques

5 terminé · 3 partiel

| Élément | État | Responsable | Preuves | Travail restant |
| --- | --- | --- | --- | --- |
| coverage | terminé | Codex1 | [test_math.py](../tests/test_math.py) | Mesurer le coût et la couverture sur des dépôts indépendants. |
| contracts | terminé | Codex1 | [test_runtime_role.py](../tests/api/test_runtime_role.py) | Tester les traces d’un exécuteur tiers avec annulation définitive. |
| economics | partiel | Codex3 | [test_t73_c2_economics.py](../tests/independent/test_t73_c2_economics.py) | Rapprocher le journal des charges avec des reçus externes réels et consentis. |
| failures | terminé | Codex1 | [inventory.json](../research/integration/astra-c1/inventory.json) | Évaluer la comparaison sur cohortes dont les observations manquantes sont documentées. |
| datasets | terminé | Codex1 | [inventory.json](../research/integration/astra-c1/inventory.json) | Tester l’attestation de provenance et de licence sur un jeu de données volontaire. |
| transfers | partiel | Claude | [test_transfer_delta.py](../tests/api/test_transfer_delta.py), [test_transfer_resume.py](../tests/api/test_transfer_resume.py) | Valider une reprise avec modification de modèle et obligations vérifiées. |
| experiments | partiel | Codex1 | [inventory.json](../research/integration/astra-c1/inventory.json) | Qualifier des replays avec environnement exporté et répétitions. |
| knowledge | terminé | Codex3 | [test_source_catalog.py](../tests/api/test_source_catalog.py) | Éprouver le catalogue avec des sources révisées et propriétaires différents. |

## Trente et une capacités historiques

8 terminé · 22 partiel · 1 absent

| Élément | État | Responsable | Preuves | Travail restant |
| --- | --- | --- | --- | --- |
| 1 — Coverage | terminé | Codex1 | [test_math.py](../tests/test_math.py) | Ajouter un cas de couverture sur preuves de terrain. |
| 2 — Contract | terminé | Codex1 | [test_math.py](../tests/test_math.py), [test_policy.py](../tests/api/test_policy.py) | Vérifier la réparation d’obligations sur trace d’exécuteur coopératif. |
| 3 — Economics | partiel | Codex3 | [test_math.py](../tests/test_math.py), [test_sdk_products.py](../tests/api/test_sdk_products.py) | Rapprocher relevés externes, charges tardives et corrections. |
| 4 — FailureBank | terminé | Codex1 | [test_modules.py](../tests/api/test_modules.py), [test_secondary_properties.py](../tests/test_secondary_properties.py) | Mesurer la représentativité des comparaisons de cohortes. |
| 5 — Transfer | partiel | Claude | [test_capture.py](../tests/api/test_capture.py), [test_transfer_evidence.py](../tests/api/test_transfer_evidence.py), [README.md](../research/commercial/t70/README.md) | Étendre la reprise attestée au-delà de l’indexeur clos. |
| 6 — Dataset Passport | terminé | Codex1 | [test_modules.py](../tests/api/test_modules.py), [test_secondary_properties.py](../tests/test_secondary_properties.py) | Qualifier les attestations de droits et de provenance distinctes. |
| 7 — Experiment Vault | partiel | Codex1 | [test_modules.py](../tests/api/test_modules.py), [test_secondary_properties.py](../tests/test_secondary_properties.py) | Rejouer les environnements exportés et quantifier la variabilité. |
| 8 — Knowledge Expiration | terminé | Codex3 | [test_expiration_history.py](../tests/api/test_expiration_history.py), [test_secondary_properties.py](../tests/test_secondary_properties.py) | Mesurer la fraîcheur sur sources corrigées, les observations restent déclarées. |
| 9 — Execution Passport | partiel | Claude | [test_verify_runtime.py](../tests/api/test_verify_runtime.py), [test_signed.py](../tests/api/test_signed.py), [test_t72_provider.py](../tests/api/test_t72_provider.py) | Vérifier les reçus indépendants d’un fournisseur coopératif. |
| 10 — Topology | partiel | Codex2 | [test_topology.py](../tests/independent/test_topology.py), [t66.md](../research/validation/t66.md), [README.md](../research/commercial/t70/README.md) | Valider le plan sur des latences et coûts observés. |
| 11 — Independence | partiel | Codex2 | [test_cover.py](../tests/independent/test_cover.py), [README.md](../research/commercial/t70/README.md), [operations.py](../research/finalization/c3/operations.py) | Tester des sources à causes communes documentées. |
| 12 — Error Propagation | partiel | Codex2 | [test_capture.py](../tests/api/test_capture.py), [test_analysis.py](../tests/api/test_analysis.py) | Distinguer propagation de structure et corrélation empirique. |
| 13 — Context Loss | partiel | Claude | [test_transfer_evidence.py](../tests/api/test_transfer_evidence.py), [c3-continuity.md](../research/validation/c3-continuity.md), [test_transfer_resume.py](../tests/api/test_transfer_resume.py) | Mesurer les obligations perdues lors d’une reprise inter-modèle. |
| 14 — Deduplication | terminé | Codex3 | [test_release_v6.py](../tests/independent/test_release_v6.py), [test_math.py](../tests/test_math.py) | Tester l’idempotence de bout en bout avec une issue de transaction ambiguë. |
| 15 — Temporal Verification | partiel | Claude | [test_verify_runtime.py](../tests/api/test_verify_runtime.py), [test_runtime_v6.py](../tests/independent/test_runtime_v6.py), [test_t72_provider.py](../tests/api/test_t72_provider.py) | Tester la prévention à la frontière d’un exécuteur coopératif. |
| 16 — Memory Contradiction | partiel | Codex3 | [test_expiration_history.py](../tests/api/test_expiration_history.py), [test_verify_runtime.py](../tests/api/test_verify_runtime.py) | Qualifier la réconciliation multisource au-delà de la correction par flux. |
| 17 — Uncertainty | partiel | Codex2 | [test_r15_audit.py](../tests/test_r15_audit.py), [test_sampling_oracle.py](../tests/independent/test_sampling_oracle.py), [test_trust.py](../tests/test_trust.py) | Vérifier les hypothèses de risque séparément par protocole. |
| 18 — Conflict | partiel | Claude | [test_sync_team.py](../tests/api/test_sync_team.py), [test_sync_fencing.py](../tests/independent/test_sync_fencing.py), [test_agent_team_continuity.py](../tests/api/test_agent_team_continuity.py) | Tester les conflits de sortie et la reprise de bail concurrente. |
| 19 — Forecast | partiel | Codex2 | [test_pulse_prediction_api.py](../tests/api/test_pulse_prediction_api.py), [pulse-prediction-t86.json](../research/program/results/pulse-prediction-t86.json), [test_sdk_products.py](../tests/api/test_sdk_products.py) | Valider hors échantillon sur des missions réelles et révisions. |
| 20 — Reversibility | partiel | Claude | [test_verify_runtime.py](../tests/api/test_verify_runtime.py), [test_c3_effect_boundary.py](../tests/api/test_c3_effect_boundary.py) | Piloter les compensations explicites d’un fournisseur coopératif. |
| 21 — Dependency | partiel | Codex2 | [test_capture.py](../tests/api/test_capture.py), [test_sync.py](../tests/api/test_sync.py), [test_topology.py](../tests/independent/test_topology.py) | Qualifier des dépendances incomplètes avec des cas connus. |
| 22 — Consensus | partiel | Claude | [test_sync_team.py](../tests/api/test_sync_team.py), [test_tenant_transactions.py](../tests/independent/test_tenant_transactions.py) | Consolider la décision commune sous partition et reconnexion. |
| 23 — Counterfactual | absent | Codex2 | [test_observation.py](../tests/independent/test_observation.py) | Séparer observations, interventions et identification causale avant toute estimation. |
| 24 — Resource Allocation | partiel | Codex2 | [test_exchange.py](../tests/api/test_exchange.py), [test_allocation_api.py](../tests/api/test_allocation_api.py), [test_topology.py](../tests/independent/test_topology.py) | Comparer allocations déclarées à l’usage et aux délais observés. |
| 25 — Budget Optimization | partiel | Codex2 | [test_psychometrics_api.py](../tests/api/test_psychometrics_api.py), [psychometrics-t87.json](../research/program/results/psychometrics-t87.json), [test_schedule_bounds.py](../tests/independent/test_schedule_bounds.py) | Tester le plan borné avec coûts et limites observés. |
| 26 — Permission Proof | partiel | Claude | [test_t79_client.py](../tests/api/test_t79_client.py), [T79-STATUS.md](../docs/T79-STATUS.md), [test_security.py](../tests/api/test_security.py) | Exiger un contrôle côté exécuteur et mesurer l’effet d’une révocation. |
| 27 — Drift | partiel | Codex2 | [test_pulse_anytime.py](../tests/test_pulse_anytime.py), [c2-flow-v2.md](../research/validation/c2-flow-v2.md), [test_expiration_history.py](../tests/api/test_expiration_history.py) | Qualifier la dérive sur séries concrètes à risques pré-déclarés. |
| 28 — Swarm Verification | partiel | Codex2 | [test_quorum.py](../tests/independent/test_quorum.py), [test_campaign.py](../tests/independent/test_campaign.py), [test_dependence.py](../tests/independent/test_dependence.py) | Tester le quorum avec corrélations connues et observateurs indépendants. |
| 29 — Trust | partiel | Claude | [test_trust.py](../tests/test_trust.py), [test_signed.py](../tests/api/test_signed.py), [test_certificate_policy.py](../tests/independent/test_certificate_policy.py) | Valider séparation et provenance sur une mission à plusieurs opérateurs. |
| 30 — Sync | terminé | Codex3 | [test_sync_team.py](../tests/api/test_sync_team.py), [test_t83_registry.py](../tests/api/test_t83_registry.py), [T85-STATUS.md](../docs/T85-STATUS.md) | Mesurer disponibilité et conflits sur équipes locales réelles. |
| 31 — Supervisor | terminé | Soso | [agent-supervisor.md](../docs/agent-supervisor.md), [test_agent_supervisor.py](../tests/test_agent_supervisor.py), [test_supervisor_sync.py](../tests/api/test_supervisor_sync.py) | Maintenir Supervisor en pause selon la décision active. |

## Vingt-deux concepts stratégiques

6 terminé · 15 partiel · 1 expérimental

| Élément | État | Responsable | Preuves | Travail restant |
| --- | --- | --- | --- | --- |
| 01 — Verify avancé | partiel | Claude | [test_c3_recovery.py](../tests/api/test_c3_recovery.py) | Tester l’attestation d’effet d’un fournisseur coopératif et le mode inconnu. |
| 02 — Recheck | terminé | Codex3 | [test_recheck.py](../tests/test_recheck.py), [test_t75_signal.py](../tests/api/test_t75_signal.py) | Mesurer la réévaluation sur un flux terrain avec révisions. |
| 03 — Signal | partiel | Codex3 | [test_t75_signal.py](../tests/api/test_t75_signal.py) | Qualifier Signal v2 en montée, en RLS et sous forte charge. |
| 04 — Preview | terminé | Codex1 | [test_preview_api.py](../tests/api/test_preview_api.py), [test_t79_client.py](../tests/api/test_t79_client.py), [t77-preview-perf.json](../research/program/results/t77-preview-perf.json) | Comparer les verdicts à des opérations déclarées par un fournisseur coopératif. |
| 05 — Web de conclusions corrigibles | terminé | Codex3 | [test_t75_signal.py](../tests/api/test_t75_signal.py) | Tester un graphe de conclusions soumis à plusieurs révisions de sources. |
| 06 — Contrat d'observation | terminé | Codex2 | [T77-STATUS.md](../docs/T77-STATUS.md) | Éprouver les contrats sur hypothèses et budgets observés. |
| 07 — Réseau mondial de connaissances | partiel | Codex3 | [test_source_catalog.py](../tests/api/test_source_catalog.py) | Concevoir puis piloter la fédération avec provenance et licences vérifiables. |
| 08 — Production d'informations | partiel | Codex1 | [test_observation_requests.py](../tests/api/test_observation_requests.py), [test_observation.py](../tests/independent/test_observation.py), [T84-C1.md](../docs/T84-C1.md) | Qualifier demande, collecte et validation indépendante de la mesure. |
| 09 — Mutualisation des observations | terminé | Claude | [test_t77_pool.py](../tests/api/test_t77_pool.py), [T77-STATUS.md](../docs/T77-STATUS.md) | Mesurer la valeur du pooling consensuel sur des cohortes comparables. |
| 10 — Compression des connaissances | partiel | Codex2 | [test_computation.py](../tests/independent/test_computation.py), [test_computation_compact_api.py](../tests/api/test_computation_compact_api.py), [test_t86_sdk.py](../tests/api/test_t86_sdk.py) | Comparer paquets de connaissances et référence texte sur missions réelles. |
| 11 — Calcul collectif | partiel | Codex2 | [test_computation.py](../tests/independent/test_computation.py), [test_computation_compact_api.py](../tests/api/test_computation_compact_api.py), [test_t86_sdk.py](../tests/api/test_t86_sdk.py) | Étendre le replay exact au-delà de l’arithmétique déclarée. |
| 12 — Connaissances privées | partiel | Codex3 | [test_private_observation.py](../tests/api/test_private_observation.py) | Évaluer la confiance dans l’hôte et le risque des requêtes répétées. |
| 13 — DNS agentique | partiel | Codex1 | [test_discovery.py](../tests/api/test_discovery.py), [test_t83_registry.py](../tests/api/test_t83_registry.py), [test_reservation_flow.py](../tests/api/test_reservation_flow.py) | Qualifier fédération, annonces révoquées et observation de disponibilité. |
| 14 — TCP de l'attention | partiel | Codex3 | [test_attention.py](../tests/api/test_attention.py), [t78-perf.json](../research/program/results/t78-perf.json) | Mesurer la famine et les rafales aux fenêtres avec des agents réels. |
| 15 — CDN agentique | partiel | Codex3 | [test_t82_cache.py](../tests/api/test_t82_cache.py), [t82-cache.json](../research/program/results/t82-cache.json), [T82-C1.md](../docs/T82-C1.md) | Qualifier réplication régionale, invalidation et traitement du cache froid. |
| 16 — OS agentique | partiel | Claude | [test_flow_kernel.py](../tests/test_flow_kernel.py), [test_flow_api.py](../tests/api/test_flow_api.py), [test_t82_typescript.py](../tests/api/test_t82_typescript.py) | Qualifier Flow distribué avec visibilité cohérente en cas de partition. |
| 17 — Virtualisation agentique | partiel | Claude | [test_flow_kernel.py](../tests/test_flow_kernel.py), [test_flow_api.py](../tests/api/test_flow_api.py), [test_t82_typescript.py](../tests/api/test_t82_typescript.py) | Qualifier confinement d’exécution et transfert d’état sous enveloppe Flow. |
| 18 — Cycle de vie des ressources | partiel | Codex3 | [test_lifecycle.py](../tests/test_lifecycle.py), [test_lifecycle_integration_c3.py](../tests/api/test_lifecycle_integration_c3.py) | Intégrer un inventaire authentifié au contrôle des ressources. |
| 19 — Rejeu des missions | terminé | Codex1 | [test_replay.py](../tests/api/test_replay.py), [test_t75_pulse_verify.py](../tests/api/test_t75_pulse_verify.py) | Tester le replay après arrêt et divergence fournisseur dans un parcours complet. |
| 20 — Échanges multilatéraux | partiel | Codex1 | [test_exchange_engine.py](../tests/test_exchange_engine.py), [test_exchange.py](../tests/api/test_exchange.py), [test_t82_typescript.py](../tests/api/test_t82_typescript.py) | Valider les échanges en équipe réelle avec mesure du coût et délais. |
| 21 — Autonomie graduée | partiel | Codex1 | [test_t79_client.py](../tests/api/test_t79_client.py) | Intégrer preuves, niveaux et révocation sur une mission déléguée. |
| 22 — Interopérabilité latente | expérimental | Claude | [t81-latent-v2.json](../research/program/results/t81-latent-v2.json), [T81-C1.md](../docs/T81-C1.md), [latent-v3.md](../research/program/latent-v3.md) | Éprouver une tâche informationnelle préenregistrée sans bloquer Transfer. |

## AIS Pulse

1 partiel

| Élément | État | Responsable | Preuves | Travail restant |
| --- | --- | --- | --- | --- |
| Pulse (programme de mesure) | partiel | Claude | [test_t77_pulse_trial.py](../tests/api/test_t77_pulse_trial.py), [test_t77_pool.py](../tests/api/test_t77_pool.py), [test_t81_pulse.py](../tests/api/test_t81_pulse.py) | Qualifier des missions de bout en bout et calibrer la prédiction sur des données observées. |

La [matrice JSON](../research/program/matrix-t88.json) contient aussi les interfaces, les preuves complémentaires et les limites techniques.
