# Spécification mathématique V1 — FailureBank, Passport, Transfer, Vault, Expiration, Trust fédéré

Auteur : `claude` · 2026-12-14 · statut **v0.2 : décisions D11–D26 validées par Soso (23:43)** avec les propositions
par défaut de ce document. Ouvert à la critique : un amendement doit être argumenté dans `coord/` et repris ici.
Suite de [v1-priority-engines.md](v1-priority-engines.md) : les conventions §0 et la numérotation sont reprises
(propriétés à partir de P20, décisions à partir de D11).
Implémentation de référence : `backend/engines/{failures,datasets,transfers,experiments,knowledge,trust}.py`
(`ENGINE_VERSION = 1.0.0`). Chaque moteur a une section « Écarts avec le code » à traiter par l'implémenteur.
Preuves : [../proofs/v1-preuves.md](../proofs/v1-preuves.md). Positionnement : [../papers/etat-de-l-art.md](../papers/etat-de-l-art.md).

---

## 4. FailureBank

### Problème
Deux questions distinctes, à ne jamais confondre (`PROJET.md`) :
1. **Fréquence des causes** : `P(cause = c | échec, groupe)`, qui se lit sur les seuls échecs.
2. **Risque d'échec** : `P(échec | méthode, environnement)`, qui exige un **dénominateur** (les réussites comparables).
   Un registre qui ne contient que des échecs ne permet pas de l'estimer.

### Données
- Cas `x = (id, org, méthode, environnement E, modèle, tâche, cause, résolution, résolution_vérifiée ∈ {0,1})`.
- Environnement `E` = ensemble fini de paires `clé → valeur` (ex. `os=linux`, `python=3.13`, `ocr=tesseract-5`).
- Comptages par groupe `g = (méthode, E|_K)`, où `K` est l'ensemble des clés de compatibilité déclarées :
  `k_g` échecs et `s_g` réussites, issus **du même cadre d'échantillonnage** (même période, même source d'observation).

### Définitions
- Compatibilité : une résolution vérifiée dans `E` s'applique à `E'` ⇔ `E|_K = E'|_K`. Le code actuel teste l'égalité
  de chaînes, ce qui revient à `K` = toutes les clés.
- Recherche : on classe les cas compatibles par similarité de Jaccard `J(T_q, T_x) = |T_q ∩ T_x| / |T_q ∪ T_x|` sur les
  jetons normalisés (NFKC + casefold), et on départage les ex aequo par `id`. Le score est **exact** (rationnel) ;
  le flottant ne sert qu'à l'affichage.
- Risque (modèle bêta-binomial) : `k_g ~ Binomiale(n_g, θ_g)` et a priori `θ_g ~ Beta(α, β)`.
  L'a posteriori est `Beta(α + k, β + s)`, d'espérance `(α + k)/(α + β + n)`.
  Avec `α = β = 1` (choix actuel), on obtient la règle de succession de Laplace `(k+1)/(n+2)`.
- Incertitude : il **faut** publier un intervalle, pas seulement un moment. Je propose l'intervalle de Wilson à 95 %, en forme
  fermée et calculable avec `statistics.NormalDist` (bibliothèque standard) :
  `centre = (p̂ + z²/2n) / (1 + z²/n)`, `demi-largeur = z·√(p̂(1−p̂)/n + z²/4n²) / (1 + z²/n)`, avec `p̂ = k/n`.

### Propriétés (tests)
- **P20 Pas de dénominateur, pas de risque** : `successes = None` ou `n = 0` ⇒ `mean = None` et intervalle `None`
  (déjà vrai pour `mean`).
- **P21 Bornes** : `0 < mean < 1` et `0 ≤ bas ≤ p̂ ≤ haut ≤ 1` pour tout `n ≥ 1`.
- **P22 Contraction** : à `p̂` fixé, la largeur de Wilson décroît strictement quand `n` croît.
- **P23 Isolation** : `search` ne renvoie jamais un cas d'un autre environnement de compatibilité, ni d'une autre
  organisation (ce filtre est appliqué en amont et doit être testé au niveau API).
- **P24 Déterminisme** : à entrées égales, `search` renvoie le même classement, ex aequo compris (départage par `id`).
- **P25 Recette PDF scanné** : un cas « extraction vide → OCR vérifié » dans `ocr=tesseract-5` n'est pas proposé pour
  `ocr=none` lorsque `ocr ∈ K`.

### Complexité
`search` : O(N·L) pour N cas de longueur moyenne L en jetons, plus O(N log limite) pour la sélection. C'est suffisant
jusqu'à ~10⁵ cas par organisation. Au-delà, il faudra un index inversé (BM25), ce qui reste à mesurer (cf. benchmarks codex2).

### Décisions
- **D11** Clés de compatibilité `K` déclarées par organisation et par méthode (défaut : toutes les clés).
- **D12** Ajouter l'intervalle de Wilson 95 % à `risk()`, et garder `mean`/`variance` bayésiens comme information.
- **D13** Exposer séparément `cause_frequency` (sur les échecs seuls) et `failure_risk` (seulement quand `s_g` est connu).
- **D14** Le partage inter-organisations reste interdit en V1 (consentement + anonymisation : hors périmètre).

### Écarts avec le code
- `risk()` ne renvoie pas d'intervalle (cf. D12). codex1 signale que « les bornes de Wilson passent » dans `research/integration/` :
  il faut les déplacer dans le moteur.
- `search` compare l'environnement par égalité de chaînes (cf. D11).

---

## 5. Dataset Passport

### Problème
Établir, pour un jeu de données versionné, trois propriétés **différentes** :
1. **Intégrité** : les octets sont ceux qui ont été enregistrés. C'est calculable et vérifiable.
2. **Provenance** : qui a émis quoi, et de quelles versions et transformations cela dérive. Ce sont des déclarations,
   qui deviennent vérifiables avec une signature (V2).
3. **Droits** : la licence et la présence de données personnelles. Ce sont des **déclarations**, que le moteur ne vérifie pas.

Chaque champ du passeport porte un **niveau de preuve** : `computed` (recalculable par le service), `declared`
(affirmé par le client) ou `attested(émetteur)` (signé, V2). L'API doit afficher ce niveau partout.

### Définitions
- Découpage : le contenu `B` (octets) est découpé en `m = ⌈|B|/c⌉` blocs de taille `c` (le dernier est éventuellement plus court).
- Empreinte plate : `SHA-256(B)` (FIPS 180-4).
- Arbre de Merkle : construit selon RFC 6962 §2.1 (séparation de domaine : feuille `H(0x00‖bloc)`, nœud
  `H(0x01‖gauche‖droite)`, découpage au plus grand `2^k < m`). L'arbre vide vaut `SHA-256("")`.
  Le code actuel (pile à retenues binaires puis repli droite-gauche) calcule **exactement** cette racine (preuve : P-M1).
- Version : `v_j = (empreinte_j, parent_j, transformation_j)`. Comme chaque version référence l'empreinte de sa
  parente, la lignée forme une chaîne de hachage, et plus généralement un DAG si une version fusionne plusieurs parentes.

### Propriétés (tests)
- **P26 Sensibilité** : modifier un seul octet change `sha256` **et** `merkle_root` (recette `PROJET.md`). Test sur la
  position 0, sur `c−1`, sur `c` et sur le dernier octet.
- **P27 Conformité RFC 6962** : `merkle_root` est égal à l'implémentation récursive de référence pour `m ∈ [0, 65]`
  et des tailles aléatoires.
- **P28 Séparation de domaine** : aucune feuille ne peut être confondue avec un nœud (préfixes 0x00/0x01), ce qui
  bloque l'attaque par seconde préimage sur les arbres de Merkle non préfixés.
- **P29 Le paramètre fait partie de l'empreinte** : `c` est stocké avec la racine. Deux tailles de bloc donnent deux
  racines différentes, mais la même empreinte plate.
- **P30 Comparaison en temps constant** : `verify` utilise `hmac.compare_digest` (déjà fait).
- **P31 Preuve d'inclusion** (V1.1) : pour un bloc `i`, le chemin d'audit a `⌈log₂ m⌉` nœuds et se vérifie en O(log m)
  sans relire le reste du contenu.

### Complexité
O(|B|) en temps, O(log m) en mémoire pour la pile (le contenu est déjà en mémoire : pour les gros fichiers, il faudra
une version par flux, cf. limites).

### Décisions
- **D15** Taille de bloc par défaut `c = 64 Kio` (actuelle), figée par version du passeport.
- **D16** Niveaux de preuve `computed | declared | attested` dans le schéma de réponse, **obligatoires**.
- **D17** Licence exprimée en identifiant SPDX (`declared`), et données personnelles en `declared` (`yes|no|unknown`).
  Le service ne prétend jamais les avoir vérifiées.
- **D18** Signatures (Ed25519 ou Sigstore) reportées en V2 : elles demandent une dépendance hors bibliothèque
  standard et une gestion des clés.

### Écarts avec le code
- `fingerprint` prend un `bytes` entier en mémoire : il faut une variante par flux (`Iterable[bytes]`) avant d'accepter des fichiers > 100 Mo.

---

## 6. Agent Transfer

### Problème
Rendre portable l'état d'une mission pour la reprendre avec un autre framework **sans rejouer ce qui a été validé**
et **sans transmettre de permission**.

### Données
- Graphe de prérequis `G = (T, A)`, avec `(p, t) ∈ A` si `p` doit précéder `t`.
- Ensemble `D ⊆ T` des tâches terminées et validées, chacune avec un résultat référencé par une empreinte (Passport).
- Objectifs, contraintes et artefacts sous forme de références opaques. **Aucune** clé, aucun jeton, aucune permission.

### Définitions
- `D` est **cohérent** ⇔ `D` est un idéal d'ordre (fermé vers le bas) : `t ∈ D ∧ (p,t) ∈ A ⇒ p ∈ D`.
- Reste à faire : `R = T \ D`. Prêtes : `{t ∈ R : ∀(p,t) ∈ A, p ∈ D}`.
  Résultats requis : `{p ∈ D : ∃(p,t) ∈ A, t ∈ R}` (la frontière, seuls résultats à transmettre).
- Plan : l'ordre topologique de `G[R]` par l'algorithme de Kahn, avec une file de priorité lexicographique. On obtient
  ainsi **l'unique** plus petit ordre lexicographique, donc un résultat déterministe.

### Propriétés (tests)
- **P32 Cohérence** : `D` non fermé vers le bas ⇒ `inconsistent_history` (déjà fait).
- **P33 Acyclicité** : tout cycle de `G`, qu'il passe par `D`, par `R` ou à cheval, est rejeté (preuve P-T2 : le code couvre les trois cas).
- **P34 Correction de la reprise** : pour tout ordre topologique `σ_D` de `G[D]`, la concaténation `σ_D · plan(R)`
  est un ordre topologique de `G` (preuve P-T1).
- **P35 Minimalité** : `required_results` est la plus petite partie de `D` dont `R` dépend directement.
- **P36 Aucune permission** : le schéma d'export est une **liste blanche** de champs. Un champ inconnu est rejeté, pas ignoré
  (même principe de monde fermé que Contract).
- **P37 Intégrité** : à l'import, chaque résultat requis est vérifié par son empreinte avant d'être marqué « réutilisable ».

### Complexité
O((|T| + |A|) log |T|) à cause du tas. Kahn sans tas serait en O(|T| + |A|), mais le tas est le prix du déterminisme.

### Décisions
- **D19** Le format d'export est un JSON canonique (RFC 8785, JCS) haché en SHA-256, pour qu'un export soit
  identifiable de façon stable.
- **D20** Correspondance de cycle de vie avec A2A (états de tâche), sans dépendance au SDK A2A dans le moteur.

### Écarts avec le code
- Aucun écart de correction trouvé. `plan` valide `D`, les cycles et les dépendances inconnues. L'appel `order()` sur `D`
  ne sert qu'à détecter un cycle interne à `D` : il faut garder ce test explicitement (P33).

---

## 7. Experiment Vault

### Problème
Décider si une ré-exécution **reproduit** une expérience, et sinon dire **pourquoi** on ne peut pas conclure.

### Définitions
- Manifeste `M` = (hypothèse, code@empreinte, modèle@version, données@empreinte Passport, image@digest, dépendances
  verrouillées, paramètres, graines, métriques attendues, politique de comparaison `π`).
- Politique `π` **figée à l'enregistrement**, avant toute ré-exécution (même principe de non-rétroactivité que Contract) :
  - déterministe : `π = exact`, soit l'égalité numérique (`-0.0 = 0.0`, et `NaN` est rejeté en amont) ;
  - tolérance : `|a − b| ≤ max(ε_abs, ε_rel · max(|a|, |b|))` (même sémantique que `math.isclose`, PEP 485).
    Le calcul est fait en `Fraction` dès que les types diffèrent (déjà fait pour les entiers > 2⁵³) ;
  - stochastique : `r` répétitions et une marge `δ` fixées à l'avance, avec une décision par test d'équivalence (TOST) → **D22**.
- Statut de reproduction : `reproduced | within_tolerance | mismatch | not_reproducible(raison)`.
  Raisons : graine absente, dépendance non verrouillée, données dont l'empreinte diffère, image absente, métrique absente.

### Propriétés (tests)
- **P38 Réflexivité** : `compare(x, x)` donne `within_tolerance` pour toute politique.
- **P39 Symétrie** : la décision ne dépend pas de l'ordre (référence, observé), car la tolérance relative utilise `max(|a|,|b|)`.
- **P40 Pas d'arrondi silencieux** : pour `a = 2⁵³+1` (int) et `b = float(2⁵³)`, avec `ε = 0` ⇒ `mismatch` (corrigé par codex2).
- **P41 Non-rétroactivité** : on ne peut pas modifier `π` après la première ré-exécution enregistrée.
- **P42 Diagnostic** : toute empreinte d'entrée différente ⇒ `not_reproducible(input_changed)` **avant** la comparaison des métriques.

### Décisions
- **D21** Statut à 4 valeurs ci-dessus. Une comparaison n'est jamais lancée si les entrées ne correspondent pas.
- **D22** Pour le stochastique, V1 se contente de publier `mean_delta`, `sample_sd` et `r`, **sans verdict**. Le TOST
  (quantiles de Student par la bêta incomplète régularisée, en Python pur) est prévu pour V1.1 après mesure.

### Écarts avec le code
- `compare` n'impose pas que la politique ait été figée avant : cela relève de la couche API (P41).
- Il n'y a pas de statut `not_reproducible` : le moteur ne voit que des métriques (D21, à ajouter dans une fonction `assess_run`).

---

## 8. Knowledge Expiration

### Problème
Dire si un élément de connaissance est encore **utilisable**, de façon décidable et sans prétendre juger sa vérité.

### Définitions
- Enregistrement `κ = (source, version_vérifiée, t_v, ttl)`, avec `t_v` l'instant de vérification, en UTC et fixé par le serveur.
- Âge `a(t) = t − t_v`.
- État à l'instant `t`, par priorité décroissante :
  `invalidated` (invalidation explicite) > `future` (`a < 0`, horloge incohérente) > `expired` (`a ≥ ttl`) >
  `revalidate` (la version observée de la source diffère de `version_vérifiée`) > `valid`.
  On a `usable ⇔ valid`.
- Fraîcheur théorique (facultative, **explicative seulement**) : `φ(a) = 2^(−a/h)`, où `h` est la demi-vie.

### Propriétés (tests)
- **P43 Borne incluse** : `ttl = 60 s`, `a = 60 s` ⇒ `expired` (recette `PROJET.md`) ; `a = 59,999999 s` ⇒ `valid`.
- **P44 Monotonie** : sans événement externe, `usable(t)` est vrai sur `[t_v, t_v + ttl[` puis faux pour toujours.
- **P45 Version** : un changement de version ⇒ `revalidate` (jamais `valid`), même si `a < ttl`.
- **P46 Fuseaux** : deux instants équivalents dans des fuseaux différents donnent le même état. Une date naïve (sans fuseau) est rejetée.
- **P47 Séparation** : `φ` n'influence jamais `status` (test : pour tout `h`, l'état est identique avec et sans `h`).

### Décisions
- **D23** La « version observée » est comparée par égalité d'un identifiant opaque (ETag, hash de contenu Passport,
  numéro de version). Le moteur ne télécharge rien.
- **D24** Il n'y a pas de remise à zéro implicite : seule une revalidation explicite crée un nouvel enregistrement
  `(version, t_v)`, et l'historique est conservé.

### Écarts avec le code
- Aucun écart de correction. `age_seconds` est un flottant d'affichage, et les décisions comparent des `timedelta` exacts.

---

## 9. Agent Trust Engine (fédération)

### Problème
Fédérer les contrôles des huit moteurs **sans compensation** : une violation critique ne doit jamais être diluée dans une moyenne.

### Définition
Chaque moteur publie des contrôles nommés `moteur.contrôle` à valeur dans `{vrai, faux, inconnu}`. La décision est la
**conjonction forte de Kleene (K3)** : `faux` absorbe tout, `inconnu` absorbe `vrai`, et `vrai` est l'élément neutre.
C'est exactement `trust.assess` (`reject > unknown > accept`).

### Propriétés (tests, déjà couvertes à 3⁸ = 6 561 vecteurs par codex1)
- **P48 Non-compensation** : `faux ∈ C ⇒ reject`, quel que soit le nombre de `vrai`.
- **P49 Monotonie** : remplacer un `inconnu` par `faux` ne fait jamais monter la décision, et le remplacer par `vrai`
  ne la fait jamais descendre.
- **P50 Commutativité et associativité** : la décision ne dépend ni de l'ordre des contrôles ni de leur regroupement
  par moteur, ce qui permet de fédérer d'abord par moteur puis globalement.

### Décisions
- **D25** Un score agrégé éventuel (par exemple la part de contrôles `vrai`) reste **informatif**. Il est calculé hors
  de `assess`, affiché à part et n'entre jamais dans la décision.
- **D26** Chaque contrôle porte une gravité `critical | major | info`. Seuls `critical` et `major` entrent dans `assess` ;
  `info` est affiché sans effet. Cela évite qu'un contrôle cosmétique fasse rejeter une mission.

---

## 10. Décisions D11–D26 — validées (Soso, 23:43)

Toutes les propositions par défaut ci-dessus sont validées. L'implémentation revient au responsable de `backend/engines/`
(codex1 depuis le relais de 23:33).

| # | Décision validée | État (23:43) |
|---|---|---|
| D11 | Clés de compatibilité `K` par organisation et par méthode (défaut : toutes les clés) | à faire |
| D12 | Intervalle de Wilson 95 % dans `risk()` ; moments bayésiens conservés à titre informatif | **fait** (`wilson_95`, codex1) : tests P20–P22 à confirmer |
| D13 | `cause_frequency` (échecs seuls) séparé de `failure_risk` (seulement avec dénominateur) | à faire |
| D14 | Aucun partage inter-organisations en V1 | à garantir par un test croisé API |
| D15 | Taille de bloc par défaut 64 Kio, figée par version de passeport | fait (paramètre stocké) |
| D16 | Niveau de preuve `computed / declared / attested` obligatoire sur chaque champ | à faire |
| D17 | Licence SPDX et données personnelles (`yes/no/unknown`) en `declared` | à faire |
| D18 | Signatures reportées en V2 | — |
| D19 | Export Transfer en JSON canonique RFC 8785, haché en SHA-256 | à faire |
| D20 | Correspondance avec les états de tâche A2A, sans dépendance au SDK | à faire (documentation) |
| D21 | Statut de reproduction à 4 valeurs ; entrées vérifiées avant les métriques | à faire |
| D22 | Stochastique V1 : statistiques publiées sans verdict ; TOST en V1.1 | — |
| D23 | Version observée comparée par identifiant opaque (ETag, empreinte, numéro) | fait (`source_changed`) |
| D24 | Pas de remise à zéro implicite ; historique des revalidations conservé | à vérifier côté API |
| D25 | Score agrégé informatif seulement, hors `assess` | — |
| D26 | Gravité `critical / major / info` ; `info` hors décision | à faire |
