# Qualification production · 23 décembre 2026

Suite de la livraison V6 validée, dont les archives (`dist/AIS-FINAL-20261223`) sont inchangées. Aucun concept ajouté, aucun écran modifié. Rien n’est publié, commité ni déployé.

**Verdict.** AIS est qualifié pour un pilote contrôlé, sur un serveur que vous administrez, derrière un proxy TLS. Il n’est pas qualifié pour un service public : il manque un audit de sécurité et de cryptographie par un tiers, des sauvegardes et une supervision, et un essai avec de vrais utilisateurs.

## Défauts trouvés et corrigés

| Défaut confirmé | Effet | Correction |
|---|---|---|
| JSON analysé avant de vérifier la clé, jusqu’à 16 Mo | Un inconnu figeait le serveur 2,2 s par requête | Au-delà de 64 Ko, une clé ou une session valide est exigée avant l’analyse. Attente maximale mesurée ensuite : 9 ms |
| Envoi lent sur `datasets/fingerprint-stream` | 16 envois d’un client bloquaient toutes les organisations | Le flux est lu avant de prendre une connexion à la base |
| Caractère nul ou demi-caractère Unicode dans un texte | Erreur 500 sur au moins six routes | Refus 422 pour toute l’API |
| Clés Ed25519 dégénérées acceptées | N’importe qui pouvait signer pour ces clés, un signataire pouvait renier ses messages | Refus dans l’API et les SDK Python et TypeScript |
| Hachage des mots de passe cinq fois sous le minimum OWASP | Mots de passe volés plus faciles à retrouver | scrypt N=2^14, r=8, p=5. Les anciens sont renouvelés à la connexion |
| Réponses sans consigne de cache | Un cache partagé pouvait servir la réponse d’un client à un autre | `Cache-Control: no-store` sur toute l’API |
| Liste des missions et comparaison des coûts : une requête SQL par mission | Débit divisé sous charge | Une requête par page. Médiane de la liste à 32 utilisateurs : 1 083 ms avant, 386 ms après |
| Image PostgreSQL par défaut | 2 failles critiques et 114 élevées | Image Alpine à jour, sans root. Voir [la migration](self-hosting.md#upgrading-the-bundled-database) |
| Image du portail | 26 failles élevées, presque toutes dans npm | npm et yarn retirés, système à jour, image de base figée |
| `start_local.py` sous Linux | Échec au démarrage : dossier des clés lisible par d’autres | Dossier privé. Linux ARM et Mac Intel ajoutés à la liste |
| Huit tests liés à un fichier du poste de Soso | Échec sur toute autre machine | Ignorés si le fichier manque |
| Test d’isolation de Signal | Échec une fois sur 16, sans défaut réel | Vraie seconde organisation |

Limites de connexion abaissées, car chaque essai coûte plus cher au serveur : 64 par adresse et 128 au total en dix secondes, au lieu de 256 et 512. Elles restent réglables.

**À savoir avant une mise à jour par Compose :** la nouvelle base démarre vide, sur un nouveau volume. L’ancien volume n’est pas touché. La procédure de copie est dans [self-hosting.md](self-hosting.md#upgrading-the-bundled-database) et a été essayée.

## Résultats

Preuves brutes : [research/validation/qualification](../research/validation/qualification).

### Isolation des organisations

Chaque requête acceptée pendant la suite de tests a été renvoyée à l’identique, sans clé, puis avec la clé d’une autre organisation dotée des mêmes droits et de tous les produits.

| Essai | Nombre | Accès obtenu à une ressource |
|---|---|---|
| Sans clé | 6 571 | 0 |
| Autre organisation | 6 672 | 0 |

223 routes couvertes. Les réponses 200 données à l’étranger sont des calculs sur ses propres données ou des listes vides. Les 2 erreurs 500 viennent d’un test qui bloque volontairement le solveur.

Les 13 modules ont aussi été essayés avec les cinq rôles : le tableau des droits par route est dans `isolation.json`.

### Entrées hostiles

18 223 requêtes générées depuis le schéma sur les 233 opérations, puis 14 000 requêtes réelles déformées : elles ont révélé l’erreur 500 du caractère nul. Après correction, 9 000 requêtes déformées de plus : aucune erreur 500. Les coupures de connexion observées au départ accompagnaient ces erreurs et ont disparu avec elles.

### Cryptographie

| Contrôle | Résultat |
|---|---|
| Ed25519 contre un vecteur publié (RFC 8032) et une arithmétique de courbe écrite à part | égal |
| Les huit points d’ordre faible, recalculés depuis l’équation de la courbe | refusés dans les trois vérificateurs |
| Certificat, journal fédéré ou message modifié, rejoué, d’une autre organisation | refusé |
| Certificat d’une clé révoquée | signalé révoqué |
| Somme sécurisée : total exact pour chaque départ, vues divergentes, étrangers, rejeux | conforme aux hypothèses écrites |
| Jetons | 256 bits aléatoires, seule leur empreinte est stockée |

### Interfaces exécutées sur l’API réelle

| Interface | Avant | Maintenant |
|---|---|---|
| REST | 230 sur 233 | 233 sur 233 |
| Outils MCP | 173 sur 173 | 173 sur 173 |
| SDK Python | 186 sur 209 méthodes | 209 sur 209 |
| SDK TypeScript | routes atteintes sur un réseau simulé | 199 sur 199 méthodes |

TypeScript : 196 méthodes émettent exactement une requête que l’API réelle a acceptée, et les 3 autres ont été exécutées directement contre elle.

### Plateformes

| Système | Contrôle | Résultat |
|---|---|---|
| Windows 11 x64, Python 3.13 | suite complète | 1 170 réussites, 0 échec, 1 ignoré |
| Linux x86_64, Python 3.12 | suite complète | 1 141 réussites, 0 échec, 30 ignorés |
| Linux x86_64, Python 3.13 | suite complète | 1 141 réussites, 0 échec, 30 ignorés |
| Linux x86_64, Python 3.14 | suite complète | 1 141 réussites, 0 échec, 30 ignorés |
| Linux ARM64, Python 3.13, processeur émulé | tests indépendants et dix fichiers d’API, pas la suite complète | 481 réussites, 2 échecs, 19 ignorés, puis les 2 réussis, voir plus bas |
| Linux x86_64 | `start_local.py` depuis l’archive | site et API ouverts, mission signée acceptée |
| macOS | aucun essai | non vérifié |

Les tests ignorés sous Linux portent sur Windows (DPAPI, dossiers liés), sur Compose absent du conteneur ou sur un fichier du poste de Soso.

Trois tests échouaient pour une raison propre au test :

- `test_signal_is_invisible_to_another_organization`, vu sous Python 3.12 : l’autre organisation était fabriquée en remplaçant la première lettre par `b`. Une fois sur 16, c’était la même organisation. En forçant ce cas, l’ancien test échoue cinq fois sur cinq et le nouveau réussit cinq fois sur cinq. L’isolation n’était pas en cause.
- `test_slow_streams_hold_no_database_connection`, vu sous ARM : il attendait une seconde fixe, trop court pour un processeur émulé. Il attend maintenant que les 40 envois soient tous en pause, ce qui est plus strict.
- `test_python_node_membership_and_session_revocation`, vu sous ARM : réussi une fois rejoué avec peu d’autres tests, en 15 s pour une limite de 30 s. Le dépassement de cette limite est probable, mais le message d’origine n’a pas été conservé.

### Images Docker

Analyse Trivy des trois images : aucune faille connue et aucun secret au 23 décembre 2026. Le résultat change avec le temps : relancez l’analyse avant chaque mise en service. Dépendances Python et npm : aucune faille connue (pip-audit, OSV).

### Charge

Critères écrits avant la mesure : aucune erreur 5xx, aucune mission perdue ou mélangée, au plus 15 connexions par processus. Aucun seuil de vitesse, car aucun objectif n’a été fixé. Mission complète : préparer, observer, clore, signer, vérifier, puis trois lectures. Conteneurs Linux sur un poste de 12 cœurs qui fait aussi tourner les clients et la base.

| Serveur | Utilisateurs simultanés | Requêtes/s | Médiane | p95 |
|---|---|---|---|---|
| 1 processus, organisations de 50 000 lignes | 1 | 56 | 12 ms | 62 ms |
| 1 processus, organisations de 50 000 lignes | 8 | 48 | 120 ms | 351 ms |
| 1 processus, organisations de 50 000 lignes | 32 | 54 | 444 ms | 1 469 ms |
| 1 processus, organisations de 50 000 lignes | 128 | 50 | 1 776 ms | 6 385 ms |
| 4 processus, organisations neuves | 8 | 329 | 22 ms | 39 ms |
| 4 processus, organisations neuves | 32 | 271 | 115 ms | 188 ms |
| 4 processus, organisations neuves | 128 | 260 | 474 ms | 644 ms |

Endurance de dix minutes, 16 utilisateurs, 4 processus, base d’un million de lignes : 25 526 missions pendant les phases à quatre processus, toutes retrouvées closes, une seule fois et dans la bonne organisation. Aucune erreur serveur. Mémoire stable vers 380 Mo, 26 connexions au plus, débit constant entre 303 et 335 requêtes/s.

À retenir : un processus sature vers 50 requêtes/s sur des organisations déjà remplies, car Python n’utilise qu’un cœur. Il faut plusieurs processus ou plusieurs conteneurs. Le rapport de cohorte de FailureBank relit tous les essais de l’organisation : 61 ms pour 10 000 essais, et ce temps croît avec leur nombre. C’est lui qui tire le p95 vers le haut. Les deux séries n’ont pas les mêmes données : elles ne mesurent pas à elles seules le gain des quatre processus.

## Refaire les mesures

```sh
# Suite complète sous Linux (PYTHON=3.12, 3.13 ou 3.14)
docker build -f Dockerfile.pilot-db -t ais-db .
docker build -f tests/qualification/Dockerfile --build-arg PYTHON=3.13 -t ais-tests .
docker run -d --name ais-test-db -e POSTGRES_USER=suite_admin -e POSTGRES_PASSWORD=local ais-db -c max_connections=400
# AIS_TEST_SERVER : adresse postgresql:// de cette base sur 127.0.0.1, avec suite_admin et son mot de passe
docker run --rm --init --network container:ais-test-db -e AIS_TEST_SERVER ais-tests

# Isolation : rejoue la suite en étranger. Trois tests qui comptent leurs propres appels échouent alors, c’est attendu.
AIS_REPLAY=replay.jsonl python -m pytest -p tests.qualification.replay_isolation tests
python -m tests.qualification.report replay.jsonl.* > isolation.json
node tests/qualification/typescript_equivalence.mjs replay.jsonl.* > typescript.json

# Charge et endurance, sur une base jetable
DATABASE_URL=... python -m tests.qualification.load http://127.0.0.1:8000 --rows 1000000 --soak 600 --out load.json
```

Ces outils sont dans le dépôt, pas dans les archives.

## Ce qui reste, hors de ma portée

| Besoin | Pourquoi |
|---|---|
| Audit de sécurité et de cryptographie par un tiers | Mes contrôles ne le remplacent pas. La somme sécurisée assemble des protocoles publiés sans relecture externe |
| Essai sur macOS et sur une machine ARM réelle | Aucun appareil disponible |
| Charge sur la machine de production | Les mesures ci-dessus viennent d’un poste de développement partagé |
| Sauvegardes, supervision, envoi d’e-mails, coffre à secrets | À choisir avec l’hébergeur |
| Fournisseur réel, deuxième organisation, utilisateurs réels | Niveaux 6 et plus des concepts |
| Prix, paiement réel, publication | Décisions de Soso |

Hors du proxy fourni en préproduction, le portail n’envoie pas les en-têtes `X-Frame-Options` et `Strict-Transport-Security` : gardez un proxy équivalent.
