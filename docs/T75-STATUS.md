# Recette locale T75 du 20 décembre 2026

**Décision.** Verify → Pulse et Signal → Recheck fonctionnent hors du dépôt, depuis les ZIP, sur PostgreSQL isolé avec rôle applicatif restreint, via SDK TypeScript et MCP, avant et après redémarrage, en installation neuve et en mise à niveau depuis T74. Recette locale uniquement : aucune validation en production, aucune publication, aucun commit, aucune dépense. Supervisor reste en pause. Frontend non modifié.

## Ce qui change

| Lot | Contrat | Preuve |
|---|---|---|
| Verify → Pulse | Session Pulse liée à `verify: {revision, criterion_sha256}`. L’observateur transmet `verify_job` ; le résultat est lu dans le label fixé de l’item de la mission Verify scellée. | [test_t75_pulse_verify.py](../tests/api/test_t75_pulse_verify.py), oracle SQL indépendant sur les tables Verify |
| Révocation et historique | Journal séparé `arrival`, `correction`, `revocation`. Statut courant sans preuve révoquée. `as_of_us` n’utilise que les preuves reçues à cet instant. | [test_t75_restart.py](../tests/api/test_t75_restart.py) (vrai processus HTTP arrêté puis relancé) |
| Cohortes comparables | `GET /v1/audit/pulse/{a}/standardized/{b}` : maturité égale, strates à poids mis en commun, `comparable=false` avec raisons sinon. | [test_t75_cohorts.py](../tests/api/test_t75_cohorts.py) |
| Signal | `/v1/audit/signal/*` : flux versionné sous verrou de ligne, curseur persistant par clé, changement d’autorité journalisé, Recheck à une séquence. `SignalFollower` côté client. | [test_t75_signal.py](../tests/api/test_t75_signal.py) |
| Matrice des concepts | Statut, artefact, test, contre-exemple, manque pour chacun des 22 concepts et Pulse. | [concepts-t75.json](../research/program/concepts-t75.json), [test_t75_concepts.py](../tests/test_t75_concepts.py) |

Règles d’admission Verify → Pulse, dans l’ordre : droit `verify` de la clé observatrice (sinon 403 `verify_unavailable`, jamais un échec), mission de la même organisation (`evidence_not_found`), scellée (`verify_open`), même commit (`revision_mismatch`), même règle (`rule_mismatch`), item observé (`item_mismatch`), non révoquée (`evidence_revoked`), rejeu cohérent (`verify_inconsistent`). Un résultat déclaré contraire au label donne `outcome_mismatch`. Une même mission ne peut pas servir deux fois la même unité (`reused_evidence`). Un rejeu exact du même `event_id` renvoie le reçu d’origine sans recréditer : le statut courant applique les révocations à chaque lecture.

## Résultats demandés

| Cas | Attendu | Observé |
|---|---|---|
| 20 missions, 11 succès, 1 échec | [55 %, 95 %] | [55 %, 95 %], égal à l’oracle SQL |
| Révocation d’un succès | [50 %, 95 %] | [50 %, 95 %], unité `revoked` dans le dénominateur |
| Nouvelle preuve d’échec sur cette unité | [50 %, 90 %] | [50 %, 90 %], événement `correction` |
| Arrêt, révocation, redémarrage, double rejeu | ni recrédit ni oubli | reçu identique deux fois, statut sans le succès, vue `as_of` antérieure inchangée |
| Taux brut 89 % → 71 % par le seul mélange | ne pas conclure à une dégradation | `raw_change=lower`, `cohort_change=equal`, `mix_shift=true` |
| Protocole différent, strate absente, pas de strates | non comparable | `comparable=false` avec `protocol_sha256`, `no_common_support`, `strata_missing` |

## Recette

| Contrôle | Résultat |
|---|---|
| Python | 732 tests réussis, aucun échec, aucun saut, 197 s, trois avertissements SWIG. Rapport privé `.local/t75/t75-full3-103320.xml`. Cluster dédié T75 PostgreSQL 17.12, base `t75_test`, migration 0010 inchangée. |
| TypeScript | Compilation puis 10 tests (9 de T74 et 1 de routage T75). |
| Ruff | `ruff check` conforme sur backend, sdk/python, tests, scripts, research/program. |
| ZIP | Générés deux fois, identiques octet pour octet. Client `bdcb615b05a9e87aa8d1fce66cd978228849420a8af6a6f0619b3eee5b136194`, serveur `4d6ba8783ffe734ccd5d2483cf529767f1f286177e152b5857dfe3bdf87163f2` dans `dist/t75-final/`. Les ZIP T74 restent intacts et conformes à leurs manifestes. |
| Pilote | [scripts/t75_pilot.py](../scripts/t75_pilot.py) : 34 contrôles sur 34. Dossier de travail hors dépôt, cluster PostgreSQL neuf, un propriétaire et un rôle runtime `NOSUPERUSER NOBYPASSRLS NOINHERIT` par base, dépendances installées hors ligne depuis le `uv.lock` des ZIP, imports vérifiés dans les dossiers extraits. Le client ne reçoit aucune URL de base. Rapport, nomenclatures (29 paquets serveur, 7 client) et journaux dans `.local/t75/pilot/`, privé. |

Le pilote bloque sur toute erreur d’installation, migration, reprise, parité HTTP/MCP ou comptage : les premiers passages ont été bloqués par trois erreurs du script lui-même et par un vrai écart de compatibilité, des champs `null` ajoutés aux reçus T74. Ce dernier est corrigé (`response_model_exclude_unset`) et couvert par un test.

## Valeur mesurée

Même scénario, mêmes missions Verify, mêmes rapports dont quatre défectueux (résultat faux, commit périmé, mission non scellée, doublon), une révocation. Aucun appel de modèle. [Banc](../research/program/t75_value.py), [résultat](../research/program/results/t75-value.json), [test](../tests/api/test_t75_value.py).

| Consommateur | Faux succès après révocation | Appels par lecture | Lignes pour un deuxième consommateur |
|---|---:|---:|---:|
| Client SQL qui croit les rapports | 4 | 0 | 12 |
| Client SQL qui revérifie chaque mission dans Verify | 0 | 15 | 33 |
| AIS Pulse | 0 | 1 | 3 |

Signal face au chemin simple à droits égaux (interroger chaque source puis appeler Recheck) : 2 appels au repos et 3 quand un fait change, contre 31 à chaque fois pour 30 dépendances. La correction T76 réévalue la fraîcheur même sans nouvel événement.

Portée : un scénario local en ASGI. L’avantage sur le client diligent porte sur les appels et l’intégration, pas sur l’exactitude. Pulse reste présenté comme capacité d’Audit ; aucun essai terrain ne justifie d’en faire le produit phare.

## Limites et suite

- Prédiction et sélection automatique de modèle non activées : aucune évaluation prospective à seuils fixés d’avance.
- Mutualisation interorganisations non construite : consentement séparé et révocable requis. La réutilisation est démontrée au sein d’une organisation.
- Interopérabilité latente maintenue en R&D.
- Signal fonctionne par interrogation, sans push ; 2 048 événements par flux. Pulse conserve 1 024 rapports par session.
- Après les dernières modifications de documentation, `test_docs` et `test_t75_concepts` ont été relancés seuls (5 réussis). Le statut de chaque concept figure dans la [matrice](../research/program/concepts-t75.json) : 5 livrés (02, 03, 05, 09 intra-organisation, 19 rejeu de journal) plus Pulse, 9 prototypes, 7 non démontrés, 1 écarté (22).
