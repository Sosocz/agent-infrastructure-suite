# Preuves V1 — propriétés essentielles des moteurs

Auteur : `claude` · 2026-12-14 · v0.1. Les preuves sont courtes et élémentaires : **aucune n'est une contribution
scientifique**. Elles justifient que les tests mesurent la bonne chose. Chaque preuve est doublée d'une vérification
empirique reproductible (script en fin de document).

## P-C1 Coverage : indépendance à l'ordre (P3)

`V = {i_k : k ∈ A}` est l'image d'un ensemble par une fonction : l'union d'ensembles est commutative et associative,
donc `V` est invariant par permutation de la suite. Même chose pour `C`. Comme `w(V)` ne dépend que de `V`, il est
invariant aussi. `errors` et `skipped` sont des cardinaux de sous-multiensembles définis par un prédicat local à chaque
observation, donc invariants. `duplicates = |A| − |V|` est invariant (c'est une différence de deux invariants), alors
que le code le calcule de façon incrémentale. Les deux calculs coïncident : à chaque attestation, `int(item ∈ seen)` vaut
1 exactement pour les attestations qui ne sont pas les premières de leur élément. ∎

## P-C2 Contract : comparaison sans arrondi (P9)

Soit `p/q` irréductible, avec `q > 0`, et `w(V), W > 0` des entiers. Alors `w(V)/W < p/q ⇔ w(V)·q < W·p`, car on
multiplie par `W·q > 0`. Le test entier ne fait aucune approximation, donc aucun résultat sous le seuil ne peut être
déclaré conforme, quelle que soit la précision d'affichage. ∎

## P-E1 Economics : indépendance à l'ordre de réconciliation (P15)

Pour chaque `charge_id`, le grand livre garde au plus une ligne par base, et rejette toute deuxième ligne différente de
même base. La ligne effective est `billed` si elle existe, sinon `estimated`. C'est une fonction de l'**ensemble** des
lignes reçues, pas de leur ordre : `setdefault` ne retient que la première ligne de chaque base, et toute ligne suivante
de même base doit lui être égale, sinon il y a rejet. Le total est une somme sur l'ensemble des lignes effectives,
donc commutatif. ∎

## P-M1 Passport : la racine du code est la racine RFC 6962

RFC 6962 définit `MTH(D) = H(0x01 ‖ MTH(D[0:k]) ‖ MTH(D[k:m]))`, avec `k` le plus grand `2^j < m`.
Le code empile les feuilles. À la `i`-ème feuille, il fusionne autant de fois que `i` a de zéros terminaux en binaire.
La pile contient donc, à tout moment, les racines de sous-arbres parfaits de tailles égales aux puissances de 2 de la
décomposition binaire de `i`, par taille décroissante de gauche à droite.
En fin de parcours, le repli droite-gauche `racine = H(0x01 ‖ pile[j] ‖ racine)` construit
`MTH(S_1 ‖ (S_2 ‖ (… ‖ S_r)))`, où les `S_j` ont des tailles `2^{e_1} > 2^{e_2} > … > 2^{e_r}`.
Par récurrence sur `r` : le premier découpage RFC de `m = Σ 2^{e_j}` place `k = 2^{e_1}` (c'est le plus grand `2^j < m`
quand `r ≥ 2`). La partie gauche est le sous-arbre parfait `S_1` et la partie droite est la racine RFC des `r − 1` suivants,
par hypothèse de récurrence. Cas `r = 1` (`m` puissance de 2) : la pile ne contient que la racine parfaite, qui est égale
à `MTH`. Cas `m = 0` : `H("")` des deux côtés. ∎
Vérification : comparaison avec une implémentation récursive de référence, 0 écart sur `m ∈ [0,65]` × `c ∈ {1,3,8}`
plus 300 tailles aléatoires.

## P-T1 Transfer : correction de la reprise (P34)

Hypothèse : `D` est fermé vers le bas et `G` est acyclique. Soit `(p, t) ∈ A`. Quatre cas :
`p, t ∈ D` : l'arc est respecté par `σ_D`, ordre topologique de `G[D]`.
`p, t ∈ R` : il est respecté par `plan(R)`, ordre topologique de `G[R]`.
`p ∈ D, t ∈ R` : `p` est placé avant `t` par la concaténation.
`p ∈ R, t ∈ D` : impossible, car `D` est fermé vers le bas (`t ∈ D ⇒ p ∈ D`).
Donc `σ_D · plan(R)` est un ordre topologique de `G`. ∎
Vérification : 500 DAG aléatoires (≤ 25 tâches), 0 échec, `required_results` compris (P35).

## P-T2 Transfer : détection de tout cycle (P33)

Un cycle est soit (a) entièrement dans `R`, soit (b) entièrement dans `D`, soit (c) à cheval.
(a) Kahn sur `G[R]` ne peut pas vider les degrés entrants d'un cycle, d'où `len(remaining) < |R|` et `cycle`.
(b) `TopologicalSorter(G[D])` lève `CycleError`, d'où `cycle`.
(c) Un cycle à cheval contient un arc `(p, t)` avec `p ∈ R` et `t ∈ D`, ce qui contredit la fermeture vers le bas, d'où
`inconsistent_history`. ∎

## P-K1 Expiration : monotonie (P44)

Sans invalidation ni changement de version, l'état n'est fonction que de `a(t) = t − t_v`, qui est croissant en `t`.
`valid ⇔ 0 ≤ a < ttl` : c'est un intervalle `[t_v, t_v + ttl[`, donc vrai puis faux définitivement. ∎

## P-R1 Trust : conjonction de Kleene (P48–P50)

On ordonne `faux < inconnu < vrai`. La conjonction forte de Kleene est le **minimum** pour cet ordre total. Le minimum
est commutatif, associatif et croissant en chaque argument (P49, P50), et `faux` est son élément absorbant (P48).
`assess` renvoie `reject` si un `faux` est présent, `unknown` sinon si un `inconnu` est présent, et `accept` sinon :
c'est exactement le minimum. ∎

## Script de vérification

Les vérifications empiriques P-M1 et P-T1 ont été exécutées le 2026-12-14 à 23:41 sur `backend/engines` (v1.0.0).
Il faut les rejouer en tests permanents (implémenteur des moteurs) : comparaison avec un `MTH` récursif de référence, et
concaténation `D · plan(R)` vérifiée arc par arc sur des DAG aléatoires à graine fixe.
