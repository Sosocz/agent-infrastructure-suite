# Signal v2 — journal PostgreSQL et compatibilité historique

Signal v1 stockait les événements et les curseurs dans le document de flux,
avec un plafond de 2 048 événements. Une publication réécrivait ce document.
Signal v2 conserve l'ID et le reçu du flux et déplace les événements dans une
table append-only. Les pointeurs courants et les curseurs occupent des tables
distinctes. Le verrou exclusif de l'en-tête attribue les séquences sans trou.
Chaque publication met à jour son pointeur et l'en-tête dans la même
transaction. Les curseurs sont monotones sous verrou d'en-tête partagé et
verrou exclusif de leur propre ligne.

La migration 0012 crée des tables avec RLS forcée. Le journal est stocké
en colonnes typées et une vue `security_invoker` reconstruit les événements au
format REST historique. Les pointeurs courants référencent les mêmes tuples
(org, flux, fait, séquence) par clé étrangère. Le rôle runtime reçoit SELECT
et INSERT pour le journal, SELECT pour la vue, et UPDATE des seules colonnes
de progression pour les pointeurs et les curseurs. Aucun DELETE ni UPDATE
du journal. Le lien du consommateur référence la clé API globale, tandis
que l'appartenance tenant/consommateur est garantie par le contexte authentifié
de l'API.

Un ancien flux est lisible en l'état. Sa première mutation effective le
convertit atomiquement sous verrou d'en-tête. Aucun DELETE de ressource et
aucune invalidation du reçu historique. Les replays existants restent possibles,
y compris lorsqu'un très ancien identifiant d'événement coïncide avec un
identifiant synthétique d'autorité. Le premier événement portant cet identifiant
reste le choix historique.

Les pages comprennent curseur, tête et événements lus dans un seul instantané.
Une évaluation courante lit les pointeurs courants dans un seul instantané.
Une séquence épinglée devenue ancienne entre deux lectures revient au journal.
La requête historique sélectionne les séquences gagnantes avant de reconstruire
leur représentation JSON. Le cache d'artefacts réutilise les mêmes pointeurs
sous les verrous d'en-têtes ordonnés et conserve les validations d'autorité,
de digest et de fraîcheur.

Le plafond d'événements est remplacé par la borne de représentation exacte
des séquences JSON (2^53−1). Le plafond de 2 048 **faits distincts** est conservé
par compatibilité avec le modèle Recheck. L'historique croît avec les événements.
Il n'existe pas encore de politique de rétention, d'archivage ou de purge
automatique. Une compaction par archive devra préserver les replays et les
évaluations aux séquences historiques. Aucun historique n'est supprimé.

## Mesures

T85 ZIP serveur contre candidat Signal v2, mêmes historiques v1 de 64, 512
et 1 800 événements, 20 opérations mesurées par route et par cas, ordre ABBA.
Le premier appel, comprenant la migration lazy, est mesuré séparément.
Les opérations mesurées passent par l'API REST authentifiée et vérifient les
versions, le cache et le numéro de séquence.

| À 1 800 événements | T85 p50 moyen | v2 JSON p50 moyen | v2 colonnes p50 moyen |
|---|---:|---:|---:|
| Publication | 46,48 ms | 13,42 ms | 12,12 ms |
| Page de 5 | 22,27 ms | 11,23 ms | 10,43 ms |
| Recheck courant | 24,48 ms | 11,54 ms | 10,63 ms |
| Cache revalidation | 24,20 ms | 11,53 ms | 10,66 ms |
| Première publication | 45,66 ms | 157,28 ms | 105,96 ms |

La variante colonnes sélectionnée réduit l'espace physique consacré aux
tables de 8,71 MB (v2 JSON) à 6,09 MB après deux passages sur des bases neuves,
contre 1,89 MB en T85. Les index et tables TOAST sont inclus. Cette mesure
porte sur les tables entières du test, pas seulement sur les octets d'une
réponse. Les petites histoires de 64 événements ont un temps proche de T85.
Le contre-coût est la première conversion et l'espace de stockage supérieur
au document v1 compressé.

Le dernier essai de l'optimisation historique à 1 800 événements passe de
18,01 ms (moyenne des p50 de deux runs colonne) à 12,44 ms (un run optimisé).
Ce dernier run sous charge hôte variable ne constitue pas un ABBA séparé.
Les distributions p50/p95/p99, CPU Python, RAM, tailles de réponses, nombre
d'instructions SQL et stockage sont dans
`research/program/results/t86-signal-v2-perf.json`.

## Validation

41/41 tests PostgreSQL ciblés sur une base 0012 neuve pour le candidat colonnes.
14/14 après le dernier changement historique. Conversion simultanée d'un
ancien flux, conservation des replays et des curseurs, passage de 2 048 à
2 049 événements, plafond de faits, cohérence des pages, recheck épinglé
pendant une publication, cache et tests runtime sous rôle restreint.
Codex2 a examiné le modèle et a rendu un avis favorable avec les limites
ci-dessus. La recette intégrée, le pilote ZIP et la migration depuis T85
restent à exécuter par Codex1 sur le lot consolidé.

Références : [PostgreSQL 17 — contraintes et clés étrangères](https://www.postgresql.org/docs/17/ddl-constraints.html),
[vues security_invoker](https://www.postgresql.org/docs/17/sql-createview.html).
