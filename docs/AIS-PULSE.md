# AIS Pulse et Recheck dans Audit

Ces extensions expérimentales utilisent le droit `audit`, les clés machine, les limites et le compteur d’Audit. Aucune collecte automatique. Le client choisit les missions autorisées et transmet des identifiants opaques. Aucun texte de conversation n’est requis. Les états restent accessibles aux gestionnaires de la même organisation. Les empreintes et identifiants peuvent rester identifiants, même sans texte.

## Contrat d’intégration

Préfixe REST `/v1/audit/`. Le SDK Python utilise `client.pulse`, le SDK TypeScript `client.pulse` avec les mêmes noms en camelCase. Les outils MCP portent le préfixe `ais_audit_pulse_` suivi du nom Python.

| Opération Python | REST | Rôle et effet |
|---|---|---|
| register_session | POST pulse/sessions | manager, fige les unités, le modèle, le protocole et le seuil |
| record_verified_outcome | POST pulse/{session_id}/observe | observer assigné, ajoute un rapport ou une correction |
| capability_status | GET pulse/{session_id}/status | manager, bornes et dette au dernier état lu |
| capability_history | GET pulse/{session_id}/history?after=0 | manager, protocole et 100 événements au plus, reprendre après le dernier seq |
| compare_sessions | GET pulse/{baseline}/compare/{candidate} | manager, comparaison sur un instantané commun |
| client.recheck | POST recheck | manager, dépendances déclarées, outil ais_audit_recheck |

Schéma détaillé dans [OpenAPI](../schemas/openapi.json). Pour l’outil MCP d’observation, transmettre `session_id` et un objet `event`. Pour les autres lectures, transmettre les paramètres de chemin et de requête à plat. La lecture de statut ou d’historique peut être comptabilisée. Un rapport accepté a une séquence de session et une révision par unité. La réception et l’expiration sont en microsecondes Unix. Aucun message n’est diffusé à des tiers.

```python
# manager et observer sont des clients configurés séparément.
session = manager.pulse.register_session({
    "request_id": "lot-01", "model_revision": "m-v1", "capability": "calcul",
    "protocol_sha256": protocol_digest, "observer": observer_public_id,
    "target_ppm": 800000, "ttl_seconds": 3600, "items": {"u1": 10, "u2": None}
})
sid = session["id"]
observer.pulse.record_verified_outcome(sid, {
    "event_id": "e1", "item": "u1", "previous_revision": 0,
    "outcome": "failure", "evidence_sha256": receipt_digest
})
assert manager.pulse.capability_status(sid)["cohort_target"] == "missed"
```

Les deux empreintes SHA-256 sont des chaînes hexadécimales minuscules. Le protocole doit identifier barème, outils, population, contexte et conditions d’inférence. Le serveur compare les empreintes déclarées sans authentifier le contenu. La séparation suit Verify et Audit, y compris les options explicites `solo` et `mixed_issuer_ack`. Deux clés opérateur peuvent dépendre de la même personne. Aucun verdict ne prouve l’indépendance organisationnelle.

Une session accepte 1 à 256 unités et 1 024 rapports. Le coût unitaire est un entier en millionièmes de l’unité monétaire du protocole, ou null si le contrôle est indisponible. Ce coût sert au classement et ne déclenche aucun achat. La clé, l’organisation et request_id fixent l’identité de session. Une répétition identique renvoie le reçu précédent. Une modification conflictuelle, une révision périmée ou la réutilisation d’une empreinte sur la même unité donne 409. Après un délai réseau, réutiliser exactement le même event_id et le même contenu. Après conflit de révision, relire l’historique avant de décider d’une correction. Une correction nécessite une nouvelle pièce. Le rôle observateur ne peut pas lire les résultats du gestionnaire.

## Interprétation et limites

Le délai facultatif `wait_seconds` court dès l’enregistrement de la cohorte. Il vaut zéro par défaut. Une unité sans rapport reste pending avant échéance, puis overdue. Ce retard ne vaut jamais échec. La liste awaiting_receipts permet d’attendre les reçus programmés avant de proposer des contrôles payants sur ces unités. Les comparaisons exigent le même délai configuré. Les âges réels peuvent différer.

Seule la dernière révision de chaque unité compte. La durée court à partir de la réception en base et ne garantit pas la date de production de la preuve. À expiration, le résultat devient inconnu. Les états pending, unknown, indirect, contradictory et expired restent dans le dénominateur. Un état contradictoire est déclaré par l’observateur. Le serveur ne le déduit pas de deux rapports successifs.

Pour N unités, S succès et F échecs encore valides, le nombre réel de succès appartient à [S, N−F] sous l’hypothèse que les rapports décisifs sont corrects. Les deux extrêmes s’obtiennent en complétant les inconnus uniformément par des échecs ou des succès. Pour 11 succès et 1 échec sur 20, la plage est donc [55 %, 95 %]. La proportion 11/12 ignore les 8 résultats manquants.

Le seuil entier est le plafond de N × target_ppm / 1 000 000. Le verdict met exige que la borne basse atteigne le seuil. Le verdict missed exige que la borne haute soit strictement inférieure. Sinon le moteur s’abstient. Chaque résolution réduit la largeur de 1/N. Le moteur classe les vérifications disponibles par coût croissant puis identifiant. Les minima favorables ou défavorables incluent les unités indisponibles. Ces valeurs ne prédisent ni le nombre réel de vérifications ni la performance future.

La comparaison exige les mêmes identifiants d’unités, capacité, protocole, observateur, séparation, seuil et durée. Elle soustrait les extrêmes opposés. Les coûts peuvent différer. Une baisse certaine sur ce lot ne diagnostique aucune cause. La comparaison ne corrige ni sélection des missions ni erreurs du vérificateur. Le registre PostgreSQL est versionné, sans garantie contre une restauration administrative. Aucun agrégat interorganisations ni entraînement, appel de modèle, autorisation ou certification.

## Preuves Verify (T75)

Une session déclarée avec `verify: {"revision": commit, "criterion_sha256": règle}` ne compte que des preuves Verify. L’observateur transmet `{"event_id", "item", "previous_revision", "verify_job"}` ; le serveur lit le label fixé de cet item dans la mission Verify scellée et en déduit `outcome` et `evidence_sha256`. La clé observatrice doit aussi détenir le droit `verify` ; sinon la réponse est 403 `verify_unavailable` et l’unité reste inconnue. Un certificat valide ne suffit pas : seul le label de l’item compte. Les refus et codes figurent dans la [recette T75](T75-STATUS.md).

Le journal distingue `arrival`, `correction` et `revocation`. Chaque lecture de statut ou d’historique inscrit d’abord les révocations Verify nouvelles, avec l’heure Verify (`revoked_at_us`) et l’heure de détection. Une unité dont la preuve courante est révoquée prend l’état `revoked`, sans retour à une preuve plus ancienne. `capability_status(sid, as_of_us=T)` donne la vue à l’instant T : seules les preuves reçues au plus tard à T comptent, et une révocation compte à partir de son heure Verify. Le détail `evidence` indique pour chaque unité `verified_at_us` et `valid_now`.

`compare_standardized(a, b)` (`GET pulse/{a}/standardized/{b}`, outil `ais_audit_pulse_compare_standardized`) compare des cohortes d’unités différentes déclarées avec `strata`. Chaque cohorte n’utilise que les preuves reçues dans le même délai après son enregistrement. Les strates reçoivent des poids mis en commun. La réponse donne l’écart brut et l’écart standardisé en millionièmes, par strate et global. Elle rend `comparable=false` avec ses raisons si le protocole, l’observateur, la séparation, la règle Verify ou le support des strates diffère.

## Signal

Flux de faits versionnés pour Recheck, sous le droit `audit`. Le gestionnaire crée un flux et nomme un éditeur, clé observatrice. Chaque publication reçoit un numéro de séquence sous verrou de ligne. Une correction nomme la version qu’elle remplace (`previous_version`), sinon 409 `stale_version`. Chaque clé gestionnaire consommatrice a son propre curseur persistant, qui ne recule jamais. La livraison est au moins une fois ; l’application est unique si le client ignore les séquences déjà appliquées, ce que fait `ais_client.signal.SignalFollower`, qui enregistre son état avant d’acquitter.

| Opération Python | REST sous `/v1/audit/signal` | Rôle |
|---|---|---|
| register_feed | POST feeds | manager |
| publish | POST {feed}/observe | éditeur assigné |
| change_authority | POST {feed}/authority | manager, journalisé |
| changes | GET {feed}/changes?after=&limit= | manager, sans `after` reprend au curseur de la clé |
| ack, cursor | POST {feed}/ack, GET {feed}/cursor | manager |
| recheck | POST {feed}/recheck | manager, faits à `at_seq`, heure du serveur |

Outils MCP `ais_audit_signal_*`, client TypeScript `client.signal`. Aucun push : les consommateurs interrogent le flux. Les verdicts ne confèrent aucun droit d’exécution.


Exemple de requête à `client.recheck` dans les deux SDK.

```json
{"facts":{"stock":{"version":"v1","observed_at":"2020-01-01T00:00:00Z","ttl_seconds":60,"present":true}},"claims":{"buy":{"supports":[["stock"]]}}}
```

Une source expirée impose ici une revérification. Chaque groupe de supports est une conjonction et chaque alternative peut suffire. Les exclusions désignent des faits. Une absence n’est établie qu’avec coverage_complete. Le serveur refuse cycles et références inconnues. L’heure de la base fait foi. Les résultats supported, contradicted et recheck ne confèrent aucun droit d’exécution. Le rejeu incrémental reste disponible dans le moteur Python local.
