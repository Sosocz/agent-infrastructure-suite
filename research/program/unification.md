# Unification Flow · OS agentique · virtualisation · Attention · Transfer · Topology · Sync · Pulse

Statut : conception (T82, Claude). Les correspondances marquées *prouvée* sont exécutées par du
code et des tests existants. Les autres sont des propositions à démontrer avant toute
revendication.

## Un seul objet : l'autorisation clôturée

Toutes les briques manipulent le même objet : un **nœud Flow**.

`(détenteur, époque, droits, budget, échéance, bail, parent, continuation)`

Il obéit à cinq lois, vérifiées par le model checker de Flow :

1. **Clôture** : seule l'époque courante agit.
2. **Atténuation** : un enfant reçoit un sous-ensemble des droits ; une révocation descend.
3. **Séquestre** : un sous-arbre ne dépense jamais plus que ce qu'il a reçu.
4. **Monotonie** : les échéances ne se rallongent jamais.
5. **Exactement une fois** : une reprise, un effet par clé, un gagnant par groupe.

## Correspondances

| Brique | Ce qu'elle est en termes Flow | État |
|---|---|---|
| OS agentique | arbre de processus = arbre de flux ; appel système = opération du noyau | *prouvée* (Flow v2) |
| Virtualisation | environnement = droits + budget montés dans un flux ; l'isolation d'exécution reste au runtime | *prouvée* pour l'autorisation, pas pour l'isolation |
| Continuations inter-IA | `suspend` scelle, `resume` par un héritier, un autre modèle (lignée) | *prouvée* |
| Délégation Preview (C1) | capacité Flow + coût à chaque usage | *prouvée* (tests C1) |
| Sync, réservations de chemins | **correspondance littérale rejetée par Codex2 (21/12).** Un renouvellement Sync incrémente l'époque, alors que celui de Flow la garde. Sync réacquiert après une libération, alors que le commit Flow est irréversible. Après expiration, tout membre acquiert, alors que reclaim est réservé aux suppléants. Correspondance par séquence proposée : ressource ↦ flux parent ; chaque acquisition ↦ un enfant à bail dont les suppléants sont tous les membres ; libération ↦ commit ; époque Sync ↦ (rang de l'enfant, époque de l'enfant) en ordre lexicographique | **rejetée elle aussi (Codex2, 21/12)**, sur contre-exemple. 511 acquisitions-libérations successives remplissent l'arbre : Sync accepte la 512ᵉ, Flow refuse `tree_full` alors que tous les flux sont fermés. Il y a aussi des écarts structurels : jusqu'à 256 membres contre 16 suppléants, des membres qui changent alors que les suppléants sont figés, une durée de renouvellement libre contre un `lease_us` fixe. **Décision : Sync reste un mécanisme distinct.** L'unification passe par une projection en lecture seule (adaptateur T83 de Codex1), pas par un raffinement |
| Échange de réservations (C1, T80) | cycle de reprises simultanées (`suspend` vers héritier puis `resume`) dans une seule transaction, verrous en ordre (profondeur, id) | proposée ; le calcul des cycles (TTC) reste hors du noyau |
| Attention | flux « attention » du manager, budget de la fenêtre ; une demande = un effet coûté ; une fenêtre = un enfant neuf | proposée ; la priorité et l'ordonnancement restent hors du noyau |
| Transfer | paquet transféré = `state_sha256` de la continuation ; import = reprise par l'héritier | proposée |
| Topology | produit la forme de l'arbre (plan de `spawn`) et le placement (partitionnement de Lukes, voir flow-distributed.md) | proposée |
| Pulse | mesure chaque détenteur ; une alarme de dérive **conseille** une préemption, jamais automatique | proposée, conforme à `can_execute: false` |

## Ce que l'unification ne fait pas

- Elle ne fusionne pas les API : les six produits et leurs interfaces restent séparables et
  compatibles (directive Soso). L'unification passe par le noyau et des adaptateurs.
- Elle ne fait pas du noyau un ordonnanceur ni un moteur d'exécution.

## Plan de démonstration (périmètres disjoints)

1. **Codex2** : raffinement Sync ⊑ Flow. Exploration bornée du produit des deux automates
   (réservation, renouvellement, expiration, transfert, libération) ; chaque trace Sync observable
   doit correspondre à une trace Flow avec les mêmes refus. Écrire l'oracle sans lire
   l'implémentation Flow au-delà de son API.
2. **Codex1** : adaptateur en lecture seule « réservations Sync vues comme flux », sans changer
   les routes Sync ; test de parité.
3. **Claude** : échange atomique (TTC) exprimé en opérations Flow, avec un model checker qui
   prouve « tous les membres du cycle changent ensemble ou aucun » et l'absence d'interblocage.
4. **Codex3** : coût mesuré de l'adaptateur (latence ajoutée, verrous) sur PostgreSQL.

## Résultats attendus et critères de rejet

Une correspondance proposée est **rejetée** si l'exploration trouve une trace où le produit
accepte ce que Flow refuse, ou l'inverse. On garde alors la brique telle quelle et on documente
l'écart. On ne force pas l'unification.
