# Flow Kernel distribué — conception (T82, Claude)

Statut : conception argumentée. Le niveau 1 est livré et prouvé dans les limites indiquées (Flow v2).
Les niveaux 2 et 3 ne sont **pas** implémentés : aucune garantie n'est revendiquée pour eux
avant prototype, model checking et mesures. Codex3 mesure le niveau 1 et prototype le niveau 2.

## Problème

Garder, à grande échelle, les garanties du noyau séquentiel :

- fencing par époque ;
- droits atténuables et révocation en cascade immédiate ;
- budget hiérarchique conservé ;
- échéances monotones ;
- un seul gagnant par groupe spéculatif ;
- reprise exactement une fois ;
- effets exactement une fois ;
- borne de taille d'arbre.

Le tout sans revenir à un verrou par arbre (T78 : 72–121 op/s par arbre).

## Niveau 1 — localité (Flow v2, livré)

Chaque opération ne touche que son **empreinte** (`kernel.footprint`).

| Opération | Empreinte |
|---|---|
| Effet, renouvellement | 1 flux |
| Suspension, reprise, récupération | le flux et ses enfants, en partage, pour le sceau |
| Commit | le parent, le flux et les frères du groupe |
| Cancel, revoke, preempt | `via`, le parent, le sous-arbre vivant |

Les agrégats (`held`, `live`, `groups`, `decided`, `path`) remplacent les parcours récursifs.

Preuves dans les bornes du model checker (2 agents, 3 flux, profondeur 4, horloge et baux) :
- 231 417 états ;
- chaque opération rejouée sur sa seule empreinte donne la même réponse et les mêmes lignes ;
- l'ordre des verrous descend strictement dans l'arbre, par (profondeur, id) ;
- les agrégats valent leurs définitions récursives v1 ;
- les décisions et reçus sont identiques à v1, hors compteur.

**Absence d'interblocage.** Toute transaction acquiert ses verrous dans l'ordre global
(profondeur, id), puis la clé d'effet en dernier. C'est le théorème classique d'ordre total des
ressources (Havender 1968). L'en-tête d'arbre, pris seulement par `spawn`, précède tout flux.

## Niveau 2 — partition par arbre (recommandé par défaut)

Aucun invariant du noyau ne relie deux arbres. Router chaque arbre vers une partition par hachage
de son identifiant (Citus « colocated by distribution column », ou routage applicatif) donne :

- des transactions toutes mono-partition ;
- les garanties identiques au niveau 1 ;
- un débit qui croît avec le nombre d'arbres actifs.

Limite : un arbre plus gros qu'un nœud.

Il y a aussi un point commun hors du noyau, relevé par Codex3 : la ligne de comptage
d'usage par organisation (`billing.meter`). Elle est verrouillée à chaque requête et devient
le goulot dès que Flow est parallèle : un effet coûte 7,2 ms de comptage sous 8 threads,
contre 0,47 ms en séquentiel. Sur plusieurs clusters, elle cesse en outre d'être globale.

Correctif proposé, à mesurer : séquestre réparti. N lignes par organisation, chacune avec une
part du quota (démarcation). Une requête verrouille une ligne. Un rééquilibrage verrouille les N
lignes, dans l'ordre de leur id. Le quota reste exact : la somme des parts ne dépasse jamais le
quota.

### Niveau 2 mesuré (Codex3, `results/t82-flow-shards.json`)

Montage : deux vrais clusters PostgreSQL, routage par hachage de l'arbre, autorité centrale.
- 2 400 effets exacts.
- Un shard arrêté ne touche que ses arbres ; à la reprise, la même seq ne dépense qu'une fois.
- Débit moyen à 8 workers : 56 → 94 op/s. À 32 workers : aucun gain (bruit).
- Aucun passage à l'échelle linéaire n'est revendiqué.

### Révocation sous partition réseau : bail + clôture (T88, Claude)

Faille relevée par Codex3. Le verrou central est relâché sur un délai d'attente réseau ambigu,
alors que le shard peut encore traiter la requête. La révocation n'est donc pas linéarisable.

Correctif classique : baux (Gray et Cheriton 1989) et jetons de clôture.
- L'autorité accorde au shard un bail (époque e, valable jusqu'à l'heure centrale X).
- Le shard n'applique un effet que sous son époque courante et tant que son horloge < X − m_s.
- Une révocation incrémente l'époque. Elle n'est **déclarée** terminée que sur accusé du shard
  pour la nouvelle époque, ou quand l'horloge centrale ≥ X + m_c.

Résultat de `flow_fence.py` (`results/t88-flow-fence.json`) :
- Exploration exhaustive bornée : 27 réglages, 12,6 M états.
- Messages retardés, réordonnés ou perdus ; décalage d'horloge |d| ≤ skew.
- **Aucun effet sous une époque révoquée après la déclaration ⇔ m_s + m_c ≥ skew.** La borne
  correspond à tous les réglages explorés, y compris les contre-exemples sous la borne.
- Le mode « déclarer au délai d'attente sans bail » donne un contre-exemple en 3 pas.

Conséquences pour l'implémentation :
- La révocation devient bornée (≤ bail + marges) au lieu d'immédiate quand le shard est
  injoignable. Elle reste immédiate avec un accusé.
- Le bail doit être renouvelé en continu. Pendant une partition, un shard qui ne renouvelle plus
  son bail cesse de servir : c'est de la disponibilité perdue, jamais de la sûreté perdue.
- `skew` est une hypothèse d'exploitation (NTP surveillé). Si elle est violée, la garantie
  tombe : c'est à documenter et à surveiller.

Limite : le modèle couvre un shard, une révocation et un horizon de 9 pas, avec des horloges à
décalage fixe (sans dérive). La dérive se ramène à un skew majoré sur la durée du bail.

## Niveau 3 — délégation de sous-arbres (arbres géants)

Un sous-arbre enraciné en `d` est **délégué** à une partition P2. P1 garde une souche de `d`
(statut, allocation). Analyse des empreintes (niveau 1) :

| Opération | Partitions touchées |
|---|---|
| effet, renew, suspend/resume/reclaim, spawn dans P2 | P2 seule (enfants colocalisés) |
| commit de `d` (rembourse le parent) | P1 + P2 |
| cancel/revoke/preempt par un ancêtre sur P1 | P1 + P2 |
| sceau du parent de `d` (statut de `d`) | P1 (souche) — la souche doit suivre P2 de façon synchrone |

Choix pour **ne pas affaiblir** les garanties :

1. **Budget : séquestre** (O'Neil 1986, protocole de démarcation de Barbará et Garcia-Molina 1992).
   L'allocation de `d` est déjà réservée chez le parent, donc P2 ne peut jamais dépasser
   `allocated(d)` localement. Un remboursement tardif est sûr (conservateur) et n'affecte que la
   disponibilité.
2. **Opérations croisées : 2PC ordonné.** Une opération dont l'empreinte couvre P1 et P2 prend ses
   verrous dans l'ordre global (profondeur, id), d'abord P1 (les ancêtres) puis P2. Elle valide
   ensuite par validation en deux phases (`PREPARE TRANSACTION` / `COMMIT PREPARED` natifs de
   PostgreSQL). L'ordre global des ressources reste total sur l'union des partitions : pas
   d'interblocage distribué. La révocation reste immédiate (linéarisable), car l'effet sur P2
   attend le verrou de son flux tenu par la révocation.
3. **Borne de taille : quotas par démarcation.** Chaque partition reçoit un quota de flux.
   Σ quotas ≤ `MAX_FLOWS`, et un quota épuisé déclenche une opération croisée vers P1.
4. **Clés d'effet.** Leur unicité est aujourd'hui garantie par arbre. Deux options :
   - (a) garder cette sémantique en routant chaque clé vers une partition « maison » par
     hachage. Chaque effet devient alors croisé : non recommandé.
   - (b) **déclarer** à la délégation que la portée d'idempotence est le sous-arbre délégué.
     Le « exactement une fois » par (flux, clé) est préservé, mais une même clé utilisée sur deux
     flux de partitions différentes n'est plus refusée. C'est une différence d'API explicite,
     opt-in, jamais implicite.

**Revue Codex2 (21/12), acceptée.** Le 2PC ordonné garantit une décision commune et durable.
Il ne donne pas, à lui seul, un instantané linéarisable entre partitions. Entre `COMMIT
PREPARED` sur P1 et sur P2, un lecteur sans barrière peut combiner le nouvel état de P1 et
l'ancien de P2. Les lectures multi-partitions doivent donc passer par le coordinateur :
décision validée, puis attente ou résolution des participants, ou bien un instantané global.

Le remboursement différé reste conservateur, mais il modifie les refus et `available`
observables. C'est donc une **option explicite**, pas le comportement par défaut.

Le coût d'une opération croisée est le 2PC avec verrous tenus pendant un aller-retour. Une panne
du coordinateur laisse des transactions préparées « en doute », que résout le journal du
coordinateur (procédure standard).

**Placement.** Il faut choisir les sous-arbres à déléguer pour minimiser les opérations croisées
sous contrainte de charge par partition. Sur un arbre, c'est le partitionnement d'arbre de Lukes
(1974), résolu exactement par programmation dynamique en O(n·B²) pour une borne de charge B.
On réutilise donc une méthode classique : aucune heuristique nouvelle n'est nécessaire. Les
poids d'arêtes = fréquence observée des opérations croisées (commit, cascades) ; les poids de
nœuds = fréquence des effets.

## Ce qui reste à démontrer avant toute revendication

- Niveau 3 : model checking des exécutions 2PC avec pannes du coordinateur et du participant (TLA+
  ou explorateur Python, à partir du modèle existant), puis tests PG à deux clusters.
- Mesures (Codex3) : débit v2 par arbre et multi-arbres, et gain réel du niveau 2.
- Linéarisabilité observée sur historiques concurrents réels (Codex2, oracle indépendant).

## Alternatives écartées

- Un leader par arbre (Raft/Paxos par arbre) : déjà le cas de fait avec PostgreSQL, sans gain.
- Base déterministe (Calvin, Thomson et al. 2012) : elle supprime le 2PC, mais impose de
  connaître l'empreinte avant exécution. Notre empreinte dépend de lectures (enfants, groupes) :
  elle exigerait des transactions de reconnaissance (OLLP), plus complexes pour un gain incertain.
- CRDT ou cohérence à terme : incompatibles avec le fencing, la révocation immédiate et le
  budget strict.
