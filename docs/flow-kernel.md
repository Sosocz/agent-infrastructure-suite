# Flow Kernel (T78)

Le noyau commun aux concepts 16 (OS agentique), 17 (virtualisation agentique), 8.1 (Flow Kernel) et 8.2
(continuations inter-IA) du MASTER ENGINEERING V2. Un seul moteur pur (`backend/engines/flow.py`)
est exécuté à l'identique par l'API PostgreSQL, le model checker et les tests.

## Modèle

Un flux est un processus d'agent. Les flux forment un arbre (512 au plus). Chaque flux porte :

| Élément | Règle | Correspondance MASTER |
|---|---|---|
| Détenteur + époque | Chaque changement de détenteur incrémente l'époque. Toute action doit présenter l'époque courante (*fencing tokens*). | `suspend_process`, `resume_process` |
| Droits | Un enfant reçoit un sous-ensemble des droits du parent. La révocation retire un droit de tout le sous-arbre (arbre de dérivation à la seL4). | `mount_agent_resource`, capacités |
| Budget | Un enfant vivant réserve toute son allocation chez son parent. Un enfant fermé rend ce qu'il n'a pas consommé. | réservations hiérarchiques |
| Échéance | Elle ne peut que se resserrer en descendant. | échéances |
| Groupe spéculatif | Le premier frère qui valide annule les autres et récupère leur budget. Un groupe décidé refuse toute nouvelle branche. | branches concurrentes |
| Continuation | `suspend` scelle un enregistrement adressé par contenu (état, obligations, droits, budget, échéance, lignée, héritiers). | continuations inter-IA |
| Héritiers | Seules les clés désignées dans le scellé peuvent reprendre. Le digest est public : il prouve *ce qui* est repris, jamais *qui* peut le reprendre. | `transfer_environment` |
| Bail (*lease*) | Facultatif. Le détenteur renouvelle (`renew`) avant l'expiration, sinon une clé suppléante (`standby`) peut récupérer le flux (`reclaim`) sans qu'un ancêtre intervienne. Le bail ne dépasse jamais l'échéance. | reprise après panne |
| Effets | Chaque effet a une clé d'idempotence. Une relance rend le premier reçu, à son seul auteur, et n'est comptée qu'une fois. | engagements |

Un « environnement virtuel » est ici l'ensemble des droits et du budget montés dans un flux. Le noyau
décide de l'autorité et de la comptabilité. **Il n'isole pas l'exécution** : c'est le rôle du runtime
qui applique ses décisions (bac à sable, conteneur).

## API (`/v1/sync/flows`, rôles manager/agent ; lecture aussi pour reader)

- `POST /v1/sync/flows` `{request_id, flow, rights, budget, deadline, model?}` : crée l'arbre. La racine est détenue par l'appelant. L'appel est idempotent.
- `POST /v1/sync/flows/{tree}/ops` : une opération parmi `spawn | effect | suspend | resume | commit | renew | reclaim | preempt | cancel | revoke`.
  `spawn` accepte `lease_us` (1 ms à 24 h) avec `standby` (clés), ou aucun des deux.
- `GET /v1/sync/flows/{tree}` : flux, détenteurs, époques, droits, budgets, digest de continuation.

L'acteur est **toujours** la clé authentifiée (`ctx.source`) : aucun champ de requête ne peut le
désigner. Un détenteur ou un héritier délégué doit être une clé active de la même organisation, avec
le rôle manager/agent et le module sync. Un arbre entier est une ligne verrouillée (`FOR UPDATE`),
donc toutes ses opérations sont sérialisées. Le nom de modèle est déclaré par l'appelant : il est
consigné dans la lignée, pas vérifié.

## Preuves

**Model checking exhaustif borné du code livré** (`tests/test_flow_kernel.py::explore`). Deux agents
tentent toutes les opérations avec des connaissances d'époque et de scellé possiblement périmées.
Chaque état atteint est vérifié : invariants du noyau, aucune opération de détenteur réussie sans
l'époque courante, reprise par un héritier seulement, une seule reprise gagnante, dépense totale
≤ budget racine.

| Modèle | Profondeur | États | Transitions | Tentatives périmées bloquées | Courses de reprise | Baux expirés récupérés | Violations | Durée |
|---|---|---|---|---|---|---|---|---|
| avec horloge et baux (dans la suite) | 4 | 406 481 | 659 800 | 60 856 | 2 262 | 776 | 0 | 71 s |
| sans baux (version précédente) | 5 | 1 114 986 | 1 958 033 | 448 345 | 18 919 | — | 0 | 259 s |

Avec les baux, le checker vérifie aussi une propriété de **progression** : dans tout état atteint, un
flux dont le bail a expiré peut être récupéré par un suppléant, si bien qu'un détenteur silencieux ne
bloque jamais un flux au-delà de son bail.

Borne : 2 agents, 3 flux, budget 3, horloge discrète sur 4 pas, profondeur indiquée. Au-delà de cette borne, la garantie
découle des tests ciblés et de l'argument structurel (chaque opération vérifie localement ses
préconditions sur l'état verrouillé). Ce n'est pas une preuve générale.

**Tests ciblés** (moteur, 13, dont baux : récupération après panne, détenteur réveillé bloqué par le *fencing*, bail borné par l'échéance) : passation inter-modèles avec fencing, digest lié à ce qui est repris,
digest public sans autorité, effets exactement une fois, reçu réservé à son auteur, budget
hiérarchique et branches spéculatives, non-amplification et échéances, cascade d'annulation, arbre
de 512 flux sans récursion.

**PostgreSQL** (`tests/api/test_flow_api.py`, 4) : un bail de 300 ms sur l'horloge du serveur
expire, puis le suppléant récupère le flux et le reprend ; l'ancien détenteur ne peut plus renouveler. deux héritiers légitimes lancent une reprise
simultanée sur deux threads et un seul gagne ; quatre relances concurrentes d'un effet donnent un
seul effet compté ; l'isolation entre organisations tient (404) ; une clé étrangère est refusée
comme détenteur ; un lecteur ne peut pas agir (403) ; un champ `actor` est rejeté (422).

## Défauts trouvés et corrigés

1. *Model checker* : une branche ajoutée à un groupe spéculatif déjà décidé pouvait valider aussi, ce
   qui donnait deux gagnants. Le groupe décidé refuse désormais toute branche (`speculative_group_decided`).
2. *Revue Codex1* : le digest, visible dans les vues, suffisait à reprendre un flux. Des héritiers
   scellés sont maintenant exigés (`not_an_heir`).
3. *Revue Codex1* : la relance d'un effet rendait son reçu à n'importe quel appelant. Elle est
   désormais réservée à l'auteur de l'effet.
4. *Revue Codex1* : les parcours récursifs dépendaient de la profondeur de l'arbre. Ils sont
   désormais itératifs (testé avec une limite de récursion Python de 120).

## Limites

- Les effets sont **déclarés** par l'agent : le noyau garantit qu'un effet non autorisé est refusé
  *avant* son exécution, seulement si le runtime consulte le noyau. Le noyau ne constate rien du
  monde extérieur.
- Un arbre tient sur une seule ligne, donc ses opérations sont sérialisées. Mesure locale
  (PostgreSQL 17 local, TestClient, 200 effets séquentiels puis 400 effets sur 8 threads,
  `effect` sur la racine) :

  | Flux dans l'arbre | p50 | p95 | Débit séquentiel | Débit sur 8 threads |
  |---|---|---|---|---|
  | 1 | 8,0 ms | 9,3 ms | 121 op/s | 128 op/s |
  | 64 | 9,5 ms | 10,8 ms | 104 op/s | 114 op/s |
  | 256 | 13,7 ms | 14,8 ms | 72 op/s | 83 op/s |

  La concurrence n'accélère pas un même arbre, comme attendu. Le coût croît avec la taille du
  document JSON réécrit. Des arbres distincts ne partagent aucun verrou (passage à l'échelle non
  mesuré ici). Pour viser plus haut, il faudrait une ligne par flux et un journal d'effets en table.
- Le journal d'effets d'un arbre est borné à 4 096 entrées (`effect_log_full`). Un travail long doit
  ouvrir un nouvel arbre ou faire archiver les reçus : la purge n'est pas encore implémentée.
- Un bail suppose que l'horloge du serveur est la seule référence. Un détenteur lent mais vivant
  perd le flux s'il ne renouvelle pas à temps : c'est voulu (sûreté avant disponibilité). Le choix
  de la durée revient à l'appelant.
- La relance d'un effet est vérifiée avant le contrôle d'époque : un ancien détenteur préempté
  peut relire le reçu de son propre effet (même clé, même requête), jamais en créer un nouveau.
  C'est voulu, pour qu'un agent coupé du réseau sache si son effet a été pris en compte
  (remarque de la revue Codex1, acceptée comme lecture).
- Raccords REST, SDK Python, MCP (`ais_sync_flow_create`, `ais_sync_flow_op`,
  `ais_sync_flow_tree`) et TypeScript : branchés par Codex1 (T78-INTEG).
