# Pilote privé · 23 décembre 2026

Suite de la qualification validée. Les archives `dist/AIS-QUALIF-20261223` et `dist/AIS-FINAL-20261223` sont inchangées. Aucun concept ajouté ou retiré, aucun écran modifié, schéma de base inchangé (0013). Rien n’est publié, commité ni déployé.

**Verdict.** La configuration du pilote privé est complète et essayée sur cette machine. Pour ouvrir à de vraies organisations, il reste à choisir un serveur, à y refaire deux vérifications (restauration, alerte reçue) et à garder la clé de sauvegarde hors ligne. Un service public demande toujours un audit indépendant.

Installation : [pilot.md](pilot.md). Incidents : [runbook.md](runbook.md). Fichiers : `infrastructure/pilot/`. Preuves : [research/validation/pilot](../research/validation/pilot).

## Ce qui est livré et vérifié ici

| Élément | Réalisation | Essai réel |
|---|---|---|
| Sauvegardes PostgreSQL | Chaque heure, chiffrées (`age`), gardées 48 h puis une par jour pendant 30 jours. Chaque copie est restaurée et comptée avant d’être déclarée bonne | 213 Mo pour une base de 4 Go et 6,4 millions de lignes, restauration d’essai comprise : 115 s |
| Restauration | Dans une base neuve, comparée puis échangée. L’ancienne est conservée | Données effacées exprès, puis restaurées : 35 tables comparées valeur par valeur, seule différence une clé révoquée depuis et restée révoquée. 30 s sur une petite base, 144 s sur 4 Go. Copie altérée et mauvaise clé : refusées, base intacte |
| Supervision et alertes | Prometheus, Alertmanager, 14 règles, envoi par webhook | Base arrêtée : alertes en 91 s, reçues par un webhook local, levées 31 s après le retour. Sauvegarde cassée : alerte en 98 s. Règles testées avec `promtool` |
| Secrets | Un fichier par mot de passe, un compte par service, l’API ne peut modifier ni les tables ni les clés | Quatre mots de passe changés sans erreur pour le client (5 s d’attente), anciens refusés. Clé de certificat changée : anciens certificats valides ; révoquée : ses certificats le disent |
| Proxy TLS | Caddy : certificat privé ou Let’s Encrypt, réseaux autorisés, en-têtes, journaux sans clé | TLS 1.3, redirection HTTP, chaîne de certificats vérifiée par les clients |
| Plusieurs processus | 1 à 12 processus API | Débit ci-dessous. Un processus tué : aucune erreur. API redémarrée : 5 s d’attente, aucune erreur. Base arrêtée brutalement : trois réponses 503, rien de perdu |
| Limites et quotas | Par adresse, clé, organisation, connexion et mois | 7 attaques, voir ci-dessous. Quota mensuel atteint : 429 pour cette organisation seulement |
| Reprise après incident | 10 procédures, une par alerte, et les cas de vol et de perte | Machine entière perdue : tout reconstruit depuis la sauvegarde et la clé hors ligne en 92 s, 35 tables identiques, anciens certificats valides |

### Débit à travers le proxy TLS

Missions complètes et signées, 20 organisations, limites désactivées pour la mesure. Client, proxy, API et base partagent 12 cœurs logiques sous Docker Desktop : un serveur dédié donnera d’autres chiffres.

| Processus | Requêtes/s, 32 utilisateurs | 95ᵉ centile | Requêtes/s, 128 utilisateurs |
|---|---|---|---|
| 1 | 85 | 540 ms | 85 |
| 2 | 156 | 323 ms | 140 |
| 4 | 248 | 204 ms | 220 |
| 8 | 356 | 168 ms | 304 |

Le premier point, répété à la fin, redonne 86. Toutes les missions acceptées ont été retrouvées dans la base, une seule fois, dans leur organisation. Ces mesures précèdent l’optimisation de FailureBank.

Avec les limites du pilote, une organisation est plafonnée à 50 requêtes par seconde.

### Abus

Un client normal, depuis une autre adresse, envoie cinq requêtes par seconde pendant chaque attaque : aucune ne lui a été refusée, et son 95ᵉ centile est resté sous 90 ms.

| Attaque, 8 s | Résultat |
|---|---|
| 13 000 requêtes sans clé | 100 servies, le reste refusé (429) |
| 12 000 clés inventées | 600 refus 401, puis 429 |
| Une clé, puis six clés d’une même organisation, à fond | 40 et 100 servies, 11 000 refusées |
| 8 000 mots de passe essayés | 10 examinés, le reste refusé |
| Corps de 20 Mo | 413 |
| 400 connexions jamais terminées | toutes fermées en 13 s |

### Deux organisations

Chacune dans son conteneur, avec deux personnes, quatre processus agents, un observateur et un relecteur aux clés distinctes. Une seule passe par le serveur MCP. 15 contrôles sur 15 pour chacune :

- un agent meurt avec sa tâche en main : un autre la reprend ;
- un agent se trompe : l’observateur recalcule, le résultat est refusé, puis refait. Aucun résultat faux accepté ;
- un fichier commun protégé par réservation : aucune écriture perdue ;
- chaque organisation vérifie hors ligne le certificat de l’autre ; un certificat modifié est refusé ;
- une déclaration signée est reçue, vérifiée, puis retirée par son auteur ;
- 310 essais d’accès avec les vrais identifiants du voisin : aucun n’aboutit.

**Limite.** Ces agents sont des programmes, pas des modèles de langage, et ces organisations ne sont pas de vrais clients.

### FailureBank : problème réel, corrigé

Critère fixé avant la mesure : optimiser si, à 100 000 enregistrements, une route dépasse 500 ms au 95ᵉ centile, ou si une organisation multiplie par plus de deux l’attente d’une autre. Les deux seuils étaient dépassés.

| Médiane à 100 000 enregistrements, même méthode | Avant | Après |
|---|---|---|
| Rapport de cohorte | 484 ms | 49 ms |
| Recherche | 1 418 ms | 375 ms |
| Attente d’un voisin pendant des rapports intensifs | 932 ms | 40 ms |
| Attente d’un voisin pendant des recherches intensives, 95ᵉ centile | 1 627 ms | 88 ms |

- L’intervalle exact était recalculé terme à terme : de 4 184 ms à 6 ms pour 100 000 essais. 4 700 intervalles et 1 800 classements comparés à l’ancien code : aucune différence.
- La recherche compare les environnements dans PostgreSQL au lieu de tout charger.
- Une organisation de 20 000 pannes ou plus fait une recherche à la fois ; la suivante reçoit 429.
- **Reste.** L’attente du voisin est encore multipliée par 2,1 à 2,5 (19 ms à 40–48 ms), au-dessus du seuil de deux. L’essentiel vient du nombre de requêtes : une route légère, à la même pression, donne déjà 34 ms. Un index apporterait un gain au-delà d’un million d’essais (254 ms mesurés), au prix d’une migration : non fait.

## Défauts trouvés en chemin

| Défaut | Correction |
|---|---|
| Sans messagerie, une invitation ne pouvait pas être remise : personne ne pouvait rejoindre une organisation | Commandes `invitation-code` et `reset-password` pour l’opérateur |
| Le SDK Python et le serveur MCP refusaient une autorité de certification privée | Réglage `AIS_CA_FILE` |
| Base interrompue : erreur 500 | 503 `database_unavailable` avec `Retry-After` |
| Une limite énorme dans le proxy épuise sa mémoire (constaté à 100 millions) | Valeurs bornées dans l’outil |
| `pytest` lancé d’un bloc échouait : deux fichiers de test du même nom | `tests/api` devient un paquet |

Tests : 1 185 réussis, 1 ignoré, après les changements du backend. Contrat OpenAPI et schémas identiques à la qualification.

Analyse Trivy des dix images, 23 décembre 2026. API, base, portail et sauvegarde : aucune faille connue. Proxy : bibliothèques corrigées à la construction, reste une faille élevée sans correctif publié (`go-jose` v3, clés JWK, fonction que cette configuration n’utilise pas). Prometheus, Alertmanager et les trois sondes : 6 à 14 signalements élevés chacun, dans leurs versions épinglées, surtout la bibliothèque Go. Elles n’écoutent que sur la machine ou le réseau interne ; mettez-les à jour dès que leurs éditeurs publient une version corrigée. Aucun secret trouvé.

## Ce qui n’est pas vérifié

| Sujet | Dépend de |
|---|---|
| Certificat public Let’s Encrypt, noms de domaine, pare-feu, débit réel | hébergeur |
| Limites par adresse avec de vrais clients : Docker Desktop masque leurs adresses, l’essai a utilisé des conteneurs | hébergeur (Linux) |
| Copie des sauvegardes sur un autre site, chiffrement du disque | hébergeur |
| Attaque distribuée, panne de la machine sans interruption | hébergeur |
| Restauration à la seconde près : le pilote peut perdre jusqu’à une heure | archivage continu, à prévoir avec l’hébergeur |
| E-mails d’invitation et de mot de passe | fournisseur de messagerie |
| Réception des alertes par une personne, surveillance extérieure du signal `Watchdog` | service d’alerte |
| Paiements | fournisseur de paiement |
| Sécurité, cryptographie, isolation | audit indépendant |
| Données personnelles, contrat, licences | conseil juridique |
| Utilité avec de vrais agents et de vrais utilisateurs | organisations pilotes |

## Rejouer les essais

Depuis le dépôt (les archives ne contiennent pas les tests). Ils détruisent la base du pilote : seulement sur une installation jetable.

```sh
docker build -f tests/qualification/Dockerfile -t ais-tests .
python tests/pilot/two_organizations.py
python tests/pilot/abuse.py
python tests/pilot/drills.py --yes-destroy <clé de sauvegarde>
```
