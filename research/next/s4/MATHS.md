# S4 : énoncés, preuves, portée

Résultats classiques réutilisés sauf mention contraire. Aucun n'est revendiqué comme découverte.

## 1. `locate` : ensemble de confiance valable à tout instant
**Cadre.** n souvenirs, S* l'ensemble périmé inconnu, |S*| ≤ m. À l'instant t, un groupe G_t choisi d'après le passé. Échec avec probabilité d si G_t ∩ S* ≠ ∅, b sinon, 0 < b < d < 1. L_t(S) : vraisemblance des issues observées si S est l'ensemble périmé. Poids w(S) > 0 fixés d'avance, de somme 1.

**Énoncé.** P(il existe t tel que L_t(S*) < α Σ_T w(T) L_t(T)) ≤ α.

**Preuve.** M_t = Σ_T w(T) L_t(T) / L_t(S*). Sous S*, le rapport de vraisemblance L_t(T)/L_t(S*) est une martingale positive de moyenne 1, même si G_t dépend du passé, car le choix du groupe s'élimine dans le rapport. M_t en est un mélange : martingale positive, M_0 = 1. L'inégalité de Ville donne P(sup M_t > 1/α) ≤ α. ∎

**Conséquence.** Tous les souvenirs présents dans chaque ensemble restant sont annoncés périmés, tous ceux absents de chacun sont annoncés frais. Avec probabilité 1 − α, toutes ces annonces sont justes ensemble et à tout instant.

**Contrôle.** Énumération exacte de toutes les suites de neuf issues, groupes choisis par le moteur (`test_s4.py`).

**Contre-exemple.** Si |S*| > m, l'énoncé ne dit rien. Mesuré : 98 % d'annonces fausses avec 4 périmés pour m = 3.

## 2. `locate` : contrôle final sans hypothèse sur m
**Énoncé.** F : souvenirs annoncés frais. On pose des tâches qui utilisent tout F. R_t : vraisemblance « aucun périmé dans F » / vraisemblance « au moins un ». On confirme quand R_t ≥ 1/α. Si F contient un périmé, P(confirmer un jour) ≤ α.

**Preuve.** Dans ce cas l'échec a pour probabilité d. E[facteur] = d · b/d + (1 − d) · (1 − b)/(1 − d) = 1. R_t est une martingale de moyenne 1, Ville conclut. m n'apparaît pas. ∎

**Coût.** Pour d = 0,95, b = 0,05, α = 0,05, deux succès suffisent.

**Limite.** Suppose que d et b ne changent pas avec la taille du groupe. À mesurer sur chaque modèle.

## 3. `equilibrium` : points de repos d'une mémoire qui s'écrit elle-même
q : part juste de la mémoire. f(q) : réussite de l'agent avec une telle mémoire. v : part des réponses vérifiées avant stockage. Dans la limite d'une grande mémoire renouvelée au hasard, dq/dt ∝ G(q) − q, avec G(q) = v + (1 − v) f(q).

**Énoncés.** (a) Si f est affine par morceaux, les points de repos sont exacts, segment par segment. (b) L'état atteint depuis q_0 est le premier point de repos rencontré dans le sens du signe de G(q_0) − q_0. (c) Cet état croît avec v : G croît avec v en tout point, donc deux trajectoires de même départ ne se croisent pas. La dichotomie sur v est donc exacte. (d) Si f' > 1/(1 − v) entre deux points stables, le même agent peut rester sain ou rester abîmé selon son départ.

**Réfutation mesurée.** f est mesurée avec des erreurs tirées au hasard. Les erreurs d'un agent se ressemblent : elles votent ensemble. Écart observé : jusqu'à 48 points sur Banking77, 65 sur CLINC150. Le modèle à une dimension ne suffit pas.

## 4. Loi de lignée
**Modèle.** Une entrée est vérifiée avec probabilité v. Sinon elle recopie une entrée passée : par un bon lien (même sens) avec probabilité h, par un mauvais lien sinon, et elle est alors fausse.

**Énoncé.** La part juste vaut q = v / (1 − (1 − v) h).

**Preuve.** On remonte la lignée d'une entrée. À chaque pas : vérifiée (v), bon lien ((1 − v) h), mauvais lien. L'entrée est juste si la première rencontre autre qu'un bon lien est une vérification : v Σ_k ((1 − v) h)^k. ∎

C'est le modèle du votant avec agents obstinés vu à rebours (Mobilia 2003). Avec v = 0 et h < 1, q tend vers 0 : sans vérification, toute mémoire qui s'écrit elle-même finit par se perdre. La vitesse de cette perte n'est pas donnée ici.

**Portée.** Copie d'un seul voisin. Un vote de plusieurs voisins corrige une partie des mauvais liens : la loi est prise comme borne basse, hypothèse E2, non prouvée.

## 5. `portfolio` : ordre glouton
Couverture séquentielle. Si les probabilités de réussite par tâche sont connues et les essais indépendants, l'ordre glouton paie au plus 4 fois le coût moyen du meilleur ordre (Feige, Lovász et Tetali 2004 ; Munagala et coll. 2005 ; Streeter et Golovin 2008). Contrôlé contre tous les ordres sur 60 cas tirés au hasard. Aucune garantie quand les taux sont estimés.
