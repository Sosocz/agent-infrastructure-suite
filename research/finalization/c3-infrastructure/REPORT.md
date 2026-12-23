# T73-C3 · intégration infrastructure Astra · 17 décembre 2026

Codex3. Coordination Codex1, contre-revue Codex2. Le MASTER-HANDOFF est prioritaire. V3 à V6 restent des compléments. Aucune étude Internet. Empreintes des sept archives dans [references.json](references.json). Le prototype n’a pas été copié dans un moteur supplémentaire.

## Delta réalisé

[Economics](../../../backend/modules/agent_economics.py) possède désormais un contrat interne de réservation en **DEMO-credit-v1**. Le gestionnaire épingle un fournisseur et sa clé, une fois à la création du pool. Une borne signée lie organisation, pool, opération, acteur, politique, unité, montant entier et échéance. Tous les chemins vérifient l’identité courante. Une ligne de pool est verrouillée avant de modifier les soldes. Une opération et une quote ont des identités stables. Un usage fournisseur ne peut être facturé sur deux opérations. Aucun parcours n’envoie une requête fournisseur.

- open_reservations provisionne le pool synthétique.
- reserve_credits immobilise la borne. Le rejeu ne donne aucun droit d’envoi.
- mark_possible_effect persiste l’état unknown.
- cancel_reservation libère seulement reserved.
- settle_reservation exige un reçu final signé et lié. Le coût au-delà de la borne est inscrit intégralement, avec uncovered et gel.
- rebuild_reservations reconstruit les soldes, opérations et index depuis le journal, vérifie les signatures, les liens, l’unicité et les transitions, puis compare les projections. Aucune réparation automatique.

Conservation contrôlée à chaque transition, **free + held + spent = cap + uncovered**. Les soldes ne deviennent pas négatifs. Les plafonds ne valent que si le fournisseur respecte la borne et si tous les chemins de dépense suivent le protocole. Aucun euro, tarif ou crédit de valeur réelle. Pas de délégation d’enveloppes dans ce premier périmètre. Aucun endpoint économique supplémentaire exposé. Codex1 décide de la façade après recette.

[Garde Verify](../../../integrations/verify/recovery.py), adaptateur local réutilisé par le [connecteur C1](../../../integrations/verify/cooperative.py). L’autorité est conservée hors des données PostgreSQL restaurées. Elle démarre fermée, vérifie l’incarnation, la politique, le fournisseur et les listes courantes d’acteurs et d’approbateurs. Les listes sont vides par défaut. Un tombstone durable lie chaque admission à l’opération et à la tentative exacte. Le fournisseur consomme le ticket une fois, immédiatement avant l’effet. Le rapprochement d’un ancien effet reste possible après retrait d’identité ou changement d’époque, sur preuve finale vérifiée. Aucune nouvelle cryptographie, Ed25519 existant pour les preuves fournisseur.

Le registre local suppose que son support et ses droits d’opérateur survivent au rollback PostgreSQL. Il ne garantit rien contre une restauration commune de PostgreSQL et du fichier d’autorité. Il n’implémente pas une synchronisation avec un IdP réel. La procédure de reprise exige freeze, vérification de l’autorité actuelle, rapprochement et ouverture explicite. Une restauration sauvage d’anciennes identités ne doit jamais être déclarée sûre par un simple checksum local.

## Tests réels du logiciel

[108 tests ciblés sous 0009](validated-0009.xml) passent sur ais_c3_astra_test, PostgreSQL 17.12. Cette série couvre les nouveaux contrats, le rôle de service non propriétaire et les chemins historiques Economics, Verify, Transfer et Sync. Elle ne s’ajoute pas aux tests T72. [16 tests Economics](processes.xml) incluent ensuite deux vrais processus partageant la même identité et douze courses annulation/envoi possible. Une seule réservation est comptée pour les deux processus. Les inconnus gardent leur exposition.

Les contre-tests de Codex2 ont révélé un défaut de reconstruction qui ne comparait initialement que les soldes. Une projection d’opération ramenée de unknown à reserved pouvait sembler courante. Le journal et tous les index sont maintenant comparés, et mark/cancel/settle refusent une projection divergente. Codex1 a également trouvé une validation d’identifiants contournée par les valeurs fausses. La sentinelle d’absence distingue désormais le cas pool des valeurs fournies. Les deux régressions sont couvertes. Le cas d’expiration C2 utilise le temps logique, sans modifier la quote signée.

[Processus HTTP fournisseur](../../../tests/api/test_t72_provider.py), registre d’effets distinct et [garde de destination](../../validation/t72-c3/provider.py). Neuf conditions couvrent refus, coupure avant ou après effet et preuve finale. Les erreurs intermédiaires de noms de paramètres pendant les éditions concurrentes ont été corrigées par gel commun de recovery_guard. Elles sont conservées dans les XML précédents.

## Restauration et reconstruction

[Programme reproductible](recovery.py) et [résultat courant](recovery-prepared-current.json). Dix-sept tables sont lues dans une transaction cohérente, copiées vers une base neuve migrée et comparées sur flux binaires ordonnés. Le compteur d’identité Sync est remis au-dessus des séquences restaurées. Ce banc spécifique PostgreSQL 17 ne constitue pas un outil général de sauvegarde ni une recette PITR.

Le snapshot est pris avant le marqueur d’envoi. Un processus produit ensuite un effet local durable et sa preuve, avec admission dans l’autorité indépendante. Après restauration de l’ancien snapshot, la tentative ne provoque aucun second appel HTTP. Le tombstone bloque la remise. Le reçu permet de rapprocher l’effet antérieur. Onze contrôles passent, dont exposition économique de 70 conservée, reconstruction comptable concordante, révocation, curseur, epoch périmé refusé, séquence de message supérieure, reprise Transfer et isolation d’une autre organisation.

La dernière reprise sous 0009, [recovery-prepared-0009.json](recovery-prepared-0009.json), transfère 6 305 452 octets. Export 198,08 ms, copie restaurée 482,68 ms, copie et vérifications 2 393,32 ms sur ce corpus. Les deux séquences PostgreSQL, suite_event_order et sync_events_seq_seq, reprennent leur watermark source. La création et la migration de la base ont eu lieu avant ce chronométrage. Ce temps ne mesure pas un RTO d’exploitation. La perte d’un marqueur de l’image PostgreSQL est volontaire. L’ancre externe conserve la preuve d’admission. Aucun RPO universel déduit.

## Performances observées

[HTTP réel, série 1](http-current.json) et [série 2](http-repeat.json). Trente requêtes après échauffement pour chaque taille. API complète, socket loopback, droits, quotas, compteurs, JSON et PostgreSQL inclus. Les limites de débit du banc sont fixées à 10 000 par clé et organisation. Les échantillons de 30 ne justifient pas un p99 robuste.

| Ressources Sync | p50 série 1 / 2 ms | p95 série 1 / 2 ms | débit séquentiel série 1 / 2 |
|---:|---:|---:|---:|
| 1 | 10,17 / 10,08 | 12,28 / 12,67 | 97,1 / 97,6 requêtes/s |
| 8 | 11,10 / 10,80 | 13,38 / 11,31 | 88,5 / 93,2 requêtes/s |
| 32 | 16,20 / 13,11 | 17,54 / 14,43 | 62,5 / 75,4 requêtes/s |

Vingt-deux instructions SQL par requête complète, indépendamment de la taille. Les cinq instructions du moteur de réservation restent inchangées. Aucun changement de backend/modules/sync.py. Les chiffres moteur T72 ne sont pas un témoin réseau équivalent. RSS du véritable processus serveur, 99,62 et 99,40 Mio. CPU serveur sur les charges des séries, 1 609,38 et 1 531,25 ms. Démarrage local observé, 1 412,52 et 1 315,22 ms. Le premier fichier http.json mesurait la mémoire du lanceur Python, ses mesures RSS et CPU sont invalides. Les latences réseau restent archivées. La correction mesure le PID communiqué par le worker.

[Economics](economics-performance.json), trois répétitions par taille et par mode, 2/8/16/32 travailleurs. Quotes préparées avant chronométrage, signatures et transactions incluses. Rejeux identiques ou opérations distinctes face à un budget de 100. Une seule réserve de 70 en mode rejeu. Au plus dix réserves de 10 en mode distinct. Toutes les reconstructions concordent. Les médianes de groupe à 32 travailleurs sont 121,07 ms et 132,77 ms. Ce sont des crédits de test. Aucune comparaison avec un registre classique à garanties identiques n’a encore été mesurée.

## Limites de recette

Les montants, modèles de fournisseur et droits hors domaine restent synthétiques. Aucun nouveau test de mission terrain ni appel de modèle dans ce lot. Tokens de cette session et coût financier complet indisponibles. L’ancre locale ne constitue pas une autorité de production indépendamment exploitée. La migration 0009 de Codex1 interdit UPDATE, DELETE et reclassification des economic_entry. [service-validated.xml](service-validated.xml) contient 17 cas dont le test de connexion avec un vrai login non propriétaire. Le login exécute reserve et unknown, mais les mutations du journal, ALTER TABLE, TRUNCATE et SET ROLE vers le migrateur sont refusés avec SQLSTATE 42501. Son accès à api_keys est SELECT avec UPDATE(name) nécessaire à FOR SHARE, sans droit de modifier les rôles ou la révocation. Codex2 a rejoué cette fixture sur sa propre base, dans un addendum distinct de sa suite de 114 tests. Le propriétaire SQL conserve ses privilèges DDL. Les ressources et index ordinaires restent modifiables et sont confrontés au journal lors de la reprise. Un préfixe ancien cohérent de tout le registre reste indétectable sans ancre externe. Le connecteur Verify et les réservations économiques ne sont pas encore couplés dans un parcours de dépense atomique. Aucune API financière stricte ni garantie de plafond de bout en bout n’est annoncée.