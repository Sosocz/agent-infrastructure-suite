# Mathématiques des moteurs S3

Chaque énoncé dit ce qui est promis, sous quelles hypothèses, et la preuve courte. Les résultats généraux viennent des articles cités. Aucun n'est revendiqué. `test_s3.py` vérifie les propriétés marquées ✔ par énumération ou calcul exact.

## `referee` : comparer sur un lot fini

Lot de N tâches, scores x₁…x_N dans [0, 1], ordre tiré au hasard, moyenne inconnue m. Après t tâches, si la moyenne du lot valait m, celle des tâches restantes vaudrait μ_t = (N m − Σ_{i≤t} x_i) / (N − t).

- **Pari.** K_t = K_{t−1} (1 + λ_t (x_t − μ_{t−1})), λ_t choisi avant de voir x_t et assez petit pour que le facteur reste positif. Sans remise, E[x_t | passé] = μ_{t−1} si la moyenne vaut m. K est donc une martingale positive de départ 1.
- **Verdict.** D'après Ville, P(∃t : K_t ≥ 2/α) ≤ α/2 par sens, donc α au total. ✔ à la frontière exacte.
- **Certitude.** Si les tâches restantes ne peuvent plus changer le résultat, le verdict est donné sans risque.
- **Plusieurs paris.** Une moyenne de martingales de même départ est une martingale : score seul, différence avec l'ancienne version et historique se combinent sans choix ni correction.

Source : [Waudby-Smith et Ramdas](https://arxiv.org/abs/2010.09686). Ce qui n'est pas promis : le nombre de tâches économisées.

## `sentinel` : une promesse tient-elle encore ?

Pertes ℓ_t dans [0, 1], hypothèse E[ℓ_t | passé] ≤ r. M_t = (M_{t−1} + 1)(1 + s(ℓ_t − r)), M_0 = 0, 0 < s < 1/r.

- **Propriété.** E[M_t | passé] ≤ M_{t−1} + 1, donc M_t − t est une surmartingale. ✔ égalité à la frontière.
- **Fausse alarme.** Soit T le premier t où M_t ≥ A. Arrêt optionnel sur T ∧ n, puis n → ∞ : E[T] ≥ E[M_T] ≥ A.
- **Mélange.** La moyenne sur plusieurs s garde la propriété.

Source : [Shin, Ramdas et Rinaldo](https://arxiv.org/abs/2203.03532). Le délai d'une vraie alarme est mesuré, pas promis.

## `credit` : effet causal d'un souvenir

Souvenir proposé, montré (a = 1) avec probabilité q connue. z = (y − b)(a/q − (1 − a)/(1 − q)), b fixé avant la tâche.

- **Sans biais.** E[z | passé] = E[y | montré] − E[y | caché], car le terme en b s'annule. Aucun modèle des tâches.
- **Intervalle.** Bernstein empirique à temps quelconque (Fan 2015, Howard 2021) sur z ramené à [0, 1], union sur souvenirs, sens et vitesses.
- **Identité.** À q = 1/2 pour tous, l'effet est l'indice de Banzhaf du souvenir. ✔

Limite : deux copies d'un même souvenir se partagent l'effet. Un effet faible ne prouve pas l'inutilité.

## `horizon`, option votes

π_i : réussite de la question i, de loi inconnue F. On voit les moments E[π^j], j ≤ k, avec k réponses. La valeur cherchée est E_F[P(Bin(n, π) > n/2)].

- **Bornes.** Plus petite et plus grande valeur sur toutes les lois F compatibles avec les comptes : programme linéaire. Par dualité faible, tout polynôme qui minore la cible partout donne une borne basse valide, même si le solveur s'arrête tôt. ✔
- **Lecture.** Borne haute proche du taux actuel : répéter ne servira pas, il faut changer de modèle.

## `forget` : effacer sans changer de réponse

Famille déclarée : règle à seuil sur un nombre, dans un sens ou l'autre, constante depuis une date inconnue. A(E, x) : côté donné par toutes les règles compatibles avec la plus longue fin de suite compatible.

- **Énoncé.** Soit L(E) les épisodes gardés. Pour toute suite F et tout x : A(E F, x) = A(L(E) F, x). ✔ passés de longueur 3 au plus, suites de longueur 2 au plus, trois valeurs.
- **Idée de preuve.** Pour un sens donné, un épisode dit c < x ou c ≥ x. S'il est suivi d'une limite au moins aussi forte du même type, toute fin de suite qui le contient contient aussi cette limite : il ne change ni les bornes, ni la date de rupture. S'il est antérieur à une contradiction déjà présente, aucune fin compatible ne l'atteint. Restent les records successifs, puis l'épisode qui marque la rupture.
- **Taille.** Ce sont des records d'une suite : de l'ordre de log n en moyenne si les nombres sont tirés au hasard, n au pire.
- **Impossibilité sans déclaration.** Pour deux mémoires différentes, une question les sépare toujours : « quel était l'épisode i ? ». Une règle d'oubli sans liste de questions ne peut pas être sûre.

Cadre général : équivalence de Myhill-Nerode, [états causaux](https://arxiv.org/abs/cond-mat/9907176).

## `adaptive_gate`, option « rounds »

Répartition du risque de [REUSE](https://arxiv.org/abs/2609.33180) à côté de la nôtre. Les deux dépensent au plus α sur l'arbre des réponses possibles. Seule la puissance diffère, selon l'espacement des bons candidats.
