# Matrice officielle des 22 concepts · T98

Mise à jour du 24/12/2026 : exécuteur isolé (16, 17, 21), attente bornée (03), tolérance numérique (08). Mise à jour du 25/12/2026 : opérations ordonnées (11), noms modifiables et recherche (13), suspension et reprise réelles d’un processus (16), inventaire Docker (18), courses de révocation (21). Niveaux inchangés : ces ajouts attendent une validation terrain.

Page produite par `python -m scripts.t98_matrix`. Échelle : 0 absent, 1 spécification, 2 prototype, 3 implémentation complète, 4 intégration à AIS, 5 validation expérimentale reproductible, 6 qualification sécurité, performance et résilience, 7 missions externes représentatives, 8 aptitude commerciale.

Concepts : 10 au niveau 5, 11 au niveau 4, 1 au niveau 2. Aucun ne dépasse 5 : les niveaux 6 à 8 demandent une revue de sécurité par un tiers, une charge prolongée et des missions externes.

**Aucune innovation scientifique originale n’est démontrée ni revendiquée.**

Les liens vers les tests et résultats s’ouvrent dans le dépôt de développement.

| Origine | Sens | Concepts |
|---|---|---|
| assemblage | méthode publiée, code et intégration AIS | 02, 05, 06, 07, 10, 12, 14, 15, 20, 21 |
| interne | conception AIS sur PostgreSQL, sans nouveauté scientifique revendiquée | 01, 03, 04, 08, 09, 11, 13, 16, 17, 18, 19 |
| hypothèse | hypothèse non validée, offerte seulement à titre expérimental | 22 |

| Concept | Niveau | État | Origine | Preuves | Prochaine action |
|---|---|---|---|---|---|
| 01 Verify avancé | 4 | partiel | interne | [test_c3_recovery.py](../tests/api/test_c3_recovery.py) | Tester l’attestation d’effet d’un fournisseur coopératif et le mode inconnu. |
| 02 Recheck | 4 | terminé | assemblage | [test_recheck.py](../tests/test_recheck.py), [test_t75_signal.py](../tests/api/test_t75_signal.py) | Mesurer la réévaluation sur un flux terrain avec révisions. |
| 03 Signal | 5 | partiel | interne | [t86-signal-v2-perf.json](../research/program/results/t86-signal-v2-perf.json), [test_long_poll.py](../tests/api/test_long_poll.py), [test_t75_signal.py](../tests/api/test_t75_signal.py) | Mesurer l’attente longue sous charge réelle de clients. |
| 04 Preview | 4 | terminé | interne | [test_preview_api.py](../tests/api/test_preview_api.py), [test_t79_client.py](../tests/api/test_t79_client.py), [t77-preview-perf.json](../research/program/results/t77-preview-perf.json) | Comparer les verdicts à des opérations déclarées par un fournisseur coopératif. |
| 05 Web de conclusions corrigibles | 5 | terminé | assemblage | [conclusion-web-t92.json](../research/program/results/conclusion-web-t92.json), [test_conclusion_web_api.py](../tests/api/test_conclusion_web_api.py), [test_conclusion_web.py](../tests/independent/test_conclusion_web.py) | Mesurer au-delà de 10 000 conclusions et sur des révisions réelles. |
| 06 Contrat d'observation | 4 | terminé | assemblage | [test_observation_api.py](../tests/api/test_observation_api.py), [test_observation.py](../tests/independent/test_observation.py), [T77-STATUS.md](../docs/T77-STATUS.md) | Éprouver les contrats sur hypothèses et budgets observés. |
| 07 Réseau mondial de connaissances | 5 | partiel | assemblage | [federation-t94.json](../research/program/results/federation-t94.json), [test_federation_api.py](../tests/api/test_federation_api.py), [test_federation.py](../tests/independent/test_federation.py) | Piloter entre deux organisations réelles sur deux réseaux. |
| 08 Production d'informations | 4 | partiel | interne | [test_observation_measurements.py](../tests/api/test_observation_measurements.py), [test_observation_tolerance.py](../tests/api/test_observation_tolerance.py), [test_observation_requests.py](../tests/api/test_observation_requests.py) | Essayer avec des capteurs ou sources réels et indépendants. |
| 09 Mutualisation des observations | 4 | terminé | interne | [test_t77_pool.py](../tests/api/test_t77_pool.py), [T77-STATUS.md](../docs/T77-STATUS.md) | Mesurer la valeur du pooling consensuel sur des cohortes comparables. |
| 10 Compression des connaissances | 5 | partiel | assemblage | [context-t95.json](../research/program/results/context-t95.json), [test_t94_clients.py](../tests/api/test_t94_clients.py), [test_computation.py](../tests/independent/test_computation.py) | Mesurer le succès des missions et le coût total avec un modèle réel. |
| 11 Calcul collectif | 5 | partiel | interne | [computation-t88.json](../research/program/results/computation-t88.json), [test_computation_bitsets.py](../tests/independent/test_computation_bitsets.py), [test_computation_ordered.py](../tests/independent/test_computation_ordered.py) | Trouver un calcul réel d’un utilisateur où la preuve et le rejeu servent. |
| 12 Connaissances privées | 5 | partiel | assemblage | [privacy-t97.json](../research/program/results/privacy-t97.json), [test_secure_sum_api.py](../tests/api/test_secure_sum_api.py), [test_secure_sum.py](../tests/independent/test_secure_sum.py) | Faire relire le protocole par un cryptographe, puis essayer entre organisations réelles. |
| 13 DNS agentique | 4 | partiel | interne | [test_directory.py](../tests/api/test_directory.py), [test_registry_activity.py](../tests/api/test_registry_activity.py), [test_a2a_cache_c3.py](../tests/api/test_a2a_cache_c3.py) | Essayer entre deux organisations réelles. |
| 14 TCP de l'attention | 5 | partiel | assemblage | [attention-t98.json](../research/program/results/attention-t98.json), [test_attention.py](../tests/api/test_attention.py), [t78-perf.json](../research/program/results/t78-perf.json) | Mesurer avec des personnes qui répondent réellement. |
| 15 CDN agentique | 5 | partiel | assemblage | [replicas-t96.json](../research/program/results/replicas-t96.json), [test_replicas.py](../tests/test_replicas.py), [test_t82_cache.py](../tests/api/test_t82_cache.py) | Mesurer entre régions réelles. |
| 16 OS agentique | 5 | partiel | interne | [t82-flow-v2-perf.json](../research/program/results/t82-flow-v2-perf.json), [test_executor.py](../tests/api/test_executor.py), [test_executor_docker.py](../tests/test_executor_docker.py) | Faire tourner l’exécuteur chez un utilisateur réel sur ses propres tâches. |
| 17 Virtualisation agentique | 4 | partiel | interne | [test_executor_docker.py](../tests/test_executor_docker.py), [test_executor.py](../tests/api/test_executor.py), [test_flow_kernel.py](../tests/test_flow_kernel.py) | Essayer l’exécuteur avec un runtime renforcé et sur une machine Linux distante. |
| 18 Cycle de vie des ressources | 4 | partiel | interne | [test_inventory.py](../tests/api/test_inventory.py), [test_inventory_docker.py](../tests/test_inventory_docker.py), [test_lifecycle.py](../tests/test_lifecycle.py) | Observer une machine réelle en service ; écrire le connecteur d’un hébergeur avec un compte chez lui. |
| 19 Rejeu des missions | 4 | terminé | interne | [test_replay_restart.py](../tests/api/test_replay_restart.py), [test_mcp.py](../tests/api/test_mcp.py), [test_replay.py](../tests/api/test_replay.py) | Tester une divergence réelle d’un fournisseur. |
| 20 Échanges multilatéraux | 4 | partiel | assemblage | [test_exchange_engine.py](../tests/test_exchange_engine.py), [test_exchange.py](../tests/api/test_exchange.py), [test_t82_typescript.py](../tests/api/test_t82_typescript.py) | Valider les échanges en équipe réelle avec mesure du coût et délais. |
| 21 Autonomie graduée | 5 | partiel | assemblage | [autonomy-t93.json](../research/program/results/autonomy-t93.json), [test_autonomy_api.py](../tests/api/test_autonomy_api.py), [test_executor.py](../tests/api/test_executor.py) | Mesurer les taux de promotion et les courses avec un exécuteur en service chez un utilisateur réel. |
| 22 Interopérabilité latente | 2 | expérimental | hypothèse | [test_latent_artifact.py](../tests/api/test_latent_artifact.py), [test_latent_transfer.py](../tests/test_latent_transfer.py), [t81-latent-v2.json](../research/program/results/t81-latent-v2.json) | Trouver une tâche où le procédé bat l’envoi direct. Sinon, le garder expérimental. |

## Détail par concept

### 01 Verify avancé

- Limite : Measure unresolved and double effects after failure with a consenting external provider.
- Références : [RFC 9162](https://www.rfc-editor.org/rfc/rfc9162.html), [RFC 8785](https://www.rfc-editor.org/rfc/rfc8785.html)
- Composants libres : PostgreSQL, SQLAlchemy, psycopg, cryptography, securesystemslib

### 02 Recheck

- Limite : Field use; facts remain declared by the publisher.
- Références : [Build Systems à la Carte](https://www.microsoft.com/en-us/research/publication/build-systems-la-carte)
- Composants libres : PostgreSQL, SQLAlchemy, psycopg

### 03 Signal

- Contenu : Depuis le 24/12, lecture avec attente bornée (paramètre wait, 10 s au plus) sur les flux Signal et la boîte Sync, dans l’API, les SDK Python et TypeScript et MCP.
- Limite : Pas d’envoi vers une adresse du client (choix de sécurité). Attente bornée à 10 s et 4 lecteurs simultanés par processus. Flux limité à 2048 événements.
- Références : [RFC 9110](https://www.rfc-editor.org/rfc/rfc9110.html)
- Composants libres : PostgreSQL, SQLAlchemy, psycopg

### 04 Preview

- Limite : Declared dependencies and scenarios only; Grants disclose a state and confer no authority to execute; External provider dry-run parity pending
- Références : aucune source externe retenue
- Composants libres : PostgreSQL, SQLAlchemy, psycopg

### 05 Web de conclusions corrigibles

- Contenu : Graphe durable de conclusions, propagation incrémentale, avis signés, historique, agenda de vérification.
- Résultat : Verdicts égaux au recalcul complet à chaque correction. 1 200 conclusions : 39 ms en HTTP contre 35 ms pour tout relire en base. Aucun gain de temps établi à cette taille (H3 fausse).
- Limite : Une organisation par graphe. La véracité des sources reste déclarée. Un cycle entre conclusions est refusé.
- Références : [Build Systems à la Carte](https://www.microsoft.com/en-us/research/publication/build-systems-la-carte)
- Composants libres : PostgreSQL, SQLAlchemy, psycopg

### 06 Contrat d'observation

- Limite : Declared finite model; No causal identification
- Références : [Confidence sequences](https://arxiv.org/abs/1810.08240)
- Composants libres : PostgreSQL, SQLAlchemy, psycopg

### 07 Réseau mondial de connaissances

- Contenu : Journaux signés par émetteur, confiance par espace de noms, détection de journaux contradictoires, rotation de clé, synchronisation entre installations.
- Résultat : 1 000 faits à deux sauts en 0,81 s. Émetteur menteur détecté par les trois nœuds. Usage arrêté 4,05 s après un silence, limite fixée à 4 s.
- Limite : Trois processus sur une machine. Un émetteur qui ment de façon constante n’est pas détecté. Pas de découverte automatique des émetteurs.
- Références : [Gossip, Certificate Transparency](https://arxiv.org/abs/1806.08817), [RFC 8785](https://www.rfc-editor.org/rfc/rfc8785.html)
- Composants libres : PostgreSQL, SQLAlchemy, psycopg, cryptography

### 08 Production d'informations

- Contenu : Chaîne complète : demande datée, relevé par l’agent qui tient la tâche, second relevé par un relecteur distinct, puis comparaison exacte. Depuis le 24/12, tolérance numérique facultative, inscrite dans le contrat haché et comparée en décimal exact.
- Limite : AIS compare deux relevés déclarés et ne mesure rien lui-même. Aucun achat ni envoi automatique.
- Références : aucune source externe retenue
- Composants libres : PostgreSQL, SQLAlchemy, psycopg

### 09 Mutualisation des observations

- Limite : Explicit mutual consent for trial aggregates only
- Références : aucune source externe retenue
- Composants libres : PostgreSQL, SQLAlchemy, psycopg

### 10 Compression des connaissances

- Contenu : Sélection de passages sous budget, passages obligatoires, empreintes, score externe facultatif.
- Résultat : À 10 % du volume, le passage utile est conservé dans 68 % des cas avec BM25, 79 % avec MiniLM, 17 % par simple troncature. H2 et H3 fausses.
- Limite : Questions construites sur la bibliothèque standard Python. La qualité des réponses d’un grand modèle n’est pas mesurée.
- Références : [BEIR](https://arxiv.org/abs/2104.08663)
- Composants libres : PostgreSQL, SQLAlchemy, psycopg

### 11 Calcul collectif

- Contenu : Opérations sur ensembles de bits (et, ou, ou exclusif) dans le calcul rejouable. Depuis le 25/12, opérations ordonnées : différence, quotient, reste, égalité, comparaison et choix conditionnel, sans changer les empreintes déjà émises.
- Limite : Arithmétique entière déclarée. Le gain dépend des expressions répétées. Une simple mise en cache est plus rapide si la preuve et le rejeu ne servent pas.
- Références : [RFC 9162](https://www.rfc-editor.org/rfc/rfc9162.html)
- Composants libres : PostgreSQL, SQLAlchemy, psycopg

### 12 Connaissances privées

- Contenu : Statistiques bruitées avec budget zCDP. Depuis T98, somme sécurisée : chaque participant masque son vecteur et ajoute sa part de bruit, l’hôte ne lit que le total bruité.
- Résultat : Attaquant le plus informé : 57 à 60 % de réussite avec budget (borne 61 %), 100 % après 200 réponses sans registre. Erreur moyenne d’un comptage à rho 0,1 : 1,7.
- Limite : Les entrées ne sont pas vérifiées : un participant peut fausser le total. Les vérifier demande un second serveur indépendant, donc un partenaire. Aucune revue cryptographique externe. L’hôte peut interrompre un tour ou publier un faux total.
- Références : [Canonne, Kamath, Steinke](https://arxiv.org/abs/2004.00010), [Bun, Steinke, zCDP](https://arxiv.org/abs/1605.02065), [Bonawitz et al., secure aggregation](https://arxiv.org/abs/1611.04482), [Kairouz, Liu, Steinke](https://arxiv.org/abs/2102.06387)
- Composants libres : PostgreSQL, SQLAlchemy, psycopg, cryptography

### 13 DNS agentique

- Contenu : Noms d’agents enregistrés à la création de l’espace et, depuis le 25/12, modifiables par un gestionnaire, avec recherche d’un agent ou d’une capacité dans tous les espaces de l’appelant, dernière activité observée, disponibilité déclarée, carte A2A confirmée par la fédération.
- Limite : Noms propres à un espace : deux espaces peuvent donner un nom à deux agents. La disponibilité est déclarée, pas garantie. Trouver un agent ne donne aucun droit.
- Références : [A2A](https://github.com/a2aproject/A2A)
- Composants libres : PostgreSQL, SQLAlchemy, psycopg

### 14 TCP de l'attention

- Contenu : File équitable au choix : part pondérée par priorité, seau à jetons, attente bornée quelle que soit la charge des autres priorités.
- Résultat : À 1,5 fois la capacité, 100 % des demandes de priorité 0 servies avant échéance contre 11 % en priorité stricte. Borne respectée sur 22 069 demandes. Trois des six critères fixés avant l’essai ne sont pas atteints, voir T98-STATUS.md.
- Limite : Charges simulées. La priorité 9 attend plus longtemps en surcharge.
- Références : Goyal, Vin, Cheng, Start-time Fair Queueing, SIGCOMM 1996
- Composants libres : PostgreSQL, SQLAlchemy, psycopg

### 15 CDN agentique

- Contenu : Lecture par empreinte depuis plusieurs copies non fiables, bascule et requête de secours.
- Résultat : 800 lectures avec pannes injectées : aucun contenu altéré accepté contre 41 sans contrôle, p99 de 41 ms contre 251 ms, 1,15 requête par lecture.
- Limite : Pannes simulées sur une machine. Aucun déploiement régional.
- Références : [The Tail at Scale](https://research.google/pubs/pub40801/), [RFC 9111](https://www.rfc-editor.org/rfc/rfc9111.html)
- Composants libres : PostgreSQL, SQLAlchemy, psycopg, httpx

### 16 OS agentique

- Contenu : Depuis le 24/12, exécuteur facultatif (integrations/executor) : une action ne s’exécute que sous claim Sync à l’époque courante, avec un permis Autonomy pour ses octets exacts, dans un conteneur Docker isolé ; le résultat est soumis avec la même époque. Depuis le 25/12, il renouvelle le bail pendant l’exécution, arrête le conteneur si le claim est perdu, et suit un flux AIS : suspension et reprise réelles du processus, arrêt à l’annulation.
- Limite : Un processus suspendu reste sur sa machine. Si l’exécuteur est tué, son conteneur reste jusqu’à ce que l’opérateur le retire. Contrôle logique dans une seule base PostgreSQL.
- Références : aucune source externe retenue
- Composants libres : PostgreSQL, SQLAlchemy, psycopg

### 17 Virtualisation agentique

- Contenu : Point de reprise de 64 Kio au plus, lisible une fois le flux repris, seulement par son détenteur courant et avec empreinte vérifiée. Depuis le 24/12, exécuteur facultatif : conteneur Docker sans réseau, système en lecture seule, sans privilèges, utilisateur 65534, mémoire, processus et durée bornés, entrées vérifiées par empreinte.
- Limite : Pas de migration d’un processus vivant entre machines. Isolation Docker seulement : aucun runtime renforcé (gVisor, Kata) essayé.
- Références : aucune source externe retenue
- Composants libres : PostgreSQL, SQLAlchemy, psycopg

### 18 Cycle de vie des ressources

- Contenu : Inventaire authentifié : enregistré par un gestionnaire, daté par le serveur, puis comparé aux réservations courantes. Depuis le 25/12, connecteur Docker en lecture seule (integrations/inventory) : conteneurs, volumes et réseaux réellement présents, comparés aux baux.
- Limite : Les étiquettes sont écrites par le créateur de la ressource. Aucune suppression automatique. Docker seulement, aucun connecteur vers un hébergeur.
- Références : aucune source externe retenue
- Composants libres : PostgreSQL, SQLAlchemy, psycopg

### 19 Rejeu des missions

- Contenu : Rejeu accessible par MCP et vérifié après redémarrage du serveur.
- Limite : Rejoue le journal AIS et la décision, pas l’exécution du modèle ni celle du fournisseur.
- Références : [W3C PROV-O](https://www.w3.org/TR/prov-o/)
- Composants libres : PostgreSQL, SQLAlchemy, psycopg

### 20 Échanges multilatéraux

- Limite : One indivisible active lease per participating agent; strict submitted preferences; Single tenant workspace and database; No payment, guarantee of participation or market clearing
- Références : [Top trading cycles](https://willsandholtz.github.io/research/sandholtztai_shapleyscarf.pdf)
- Composants libres : PostgreSQL, SQLAlchemy, psycopg

### 21 Autonomie graduée

- Contenu : Niveaux gagnés par preuves séquentielles, permis à usage unique, audit aléatoire, rétrogradation, expiration. Depuis le 24/12, l’exécuteur rachète le permis avec l’empreinte de l’action avant tout lancement. Depuis le 25/12, courses mesurées contre PostgreSQL : 40 rachats lancés en même temps qu’une réinitialisation, et une clé révoquée pendant une série de rachats ; aucun permis utilisé après le retrait.
- Résultat : Agent exactement au seuil de risque : 4 % de promotions injustifiées, contre 33 % (postérieur à 95 %) et 100 % (30 succès de suite). Agent sûr : coût 2 467 contre 4 000 sous supervision totale.
- Limite : Simulation pour les taux de promotion. Sous dérive, la règle des 30 succès coûte moins (3 450 contre 4 650). L’exécuteur exige le permis et n’exécute que les octets autorisés, une fois ; les effets hors du conteneur ne sont pas couverts.
- Références : [Shin, Ramdas, Rinaldo, e-detectors](https://arxiv.org/abs/2203.03532)
- Composants libres : PostgreSQL, SQLAlchemy, psycopg

### 22 Interopérabilité latente

- Contenu : Adaptateur expérimental facultatif dans Transfer : signature relative d’un vecteur, calculée chez le client, en Python et TypeScript.
- Résultat : Essai synthétique au critère fixé d’avance : 256 cibles sur 256 retrouvées, mais avec 24 octets contre 3 pour l’envoi direct des attributs. Critère non atteint.
- Limite : Aucun avantage démontré sur l’envoi du texte ou de la réponse, dans aucune des six paires essayées. AIS vérifie l’intégrité, pas le sens.
- Références : aucune source externe retenue
- Composants libres : aucun

Les 31 capacités gardent leur niveau : voir [MATRIX-T97.md](MATRIX-T97.md#capacités).

Composants communs à tous les services : FastAPI, Uvicorn, Pydantic, Alembic, OpenTelemetry. Licences dans [third-party-licenses](../third-party-licenses).
