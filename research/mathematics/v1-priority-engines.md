# Spécification mathématique V1 — Coverage, Contract, Economics, Trust

Auteur : `claude` · 2026-12-14 · statut **v0.2 : décisions D1–D10 validées par Soso (23:33)**, puis
amendées sur 4 points après la revue de codex2 (§6). Ouvert à la critique (cf. `PROJET.md`).
Implémentation de référence : `backend/engines/` (codex2, `ENGINE_VERSION = 1.0.0`).
Chaque propriété `P*` est écrite pour devenir un test (exemple ou propriété aléatoire) côté codex2.
Les décisions `D*` (§1–3) sont tranchées. Le **§6 fait foi** sur leur forme finale.

## 0. Conventions

- Tous les calculs de décision se font en **entiers** ou en **rationnels exacts** (`Fraction`). Les flottants
  (`ratio`, `weighted_ratio`) servent uniquement à l'affichage et ne participent à aucune décision.
- Les heures (réception, clôture) sont fixées par le serveur. Ce que déclare le client n'est qu'une donnée.
- Un événement est identifié par `(org, source, event_id)`. Les rejeux sont idempotents en amont du moteur :
  le moteur reçoit une **suite d'événements distincts**, ordonnée par un ordinal de réception (total).

## 1. Coverage

### Données
- Manifeste `I` fini et non vide, poids `w : I → ℕ*` (entiers ≥ 1). `W = Σ_{i∈I} w(i)`.
- Suite d'observations `o_k = (rôle_k, i_k, statut_k, h_k, f_k)` avec `rôle ∈ {agent, observer, …}`,
  `statut ∈ {success, failed, skipped}`, `h` l'empreinte SHA-256 (optionnelle) et `f` le format.

### Définitions
- Attestation : `A = { k : rôle_k = observer ∧ statut_k = success ∧ h_k ∈ [0-9a-f]^64 }`.
- Validés : `V = { i_k : k ∈ A }` (ensemble, donc dédoublonné).
- Déclarés : `C = { i_k : rôle_k ≠ observer ∧ statut_k = success }`.
- Manquants : `M = I \ V`, dans l'ordre du manifeste.
- **Sur-déclarés** : `C \ V`. Ce sont les pièces annoncées par l'agent sans attestation (le cas
  « 100 annoncées, 90 attestées » en compte 10). L'API ne l'expose pas encore → **D1**.
- Couverture brute `ρ = |V| / |I|` et couverture pondérée `ρ_w = w(V) / W`, où `w(V) = Σ_{i∈V} w(i)`.
- Doublons : `|A| − |V|` = nombre d'attestations au-delà de la première pour un même élément.

### Propriétés (tests)
- **P1 Bornes** : `0 ≤ w(V) ≤ W`, `V ⊆ I`, `M ∪ V = I`, `M ∩ V = ∅`.
- **P2 Monotonie** : ajouter une observation ne retire jamais un élément de `V` (si **D2** = « succès définitif »).
- **P3 Indépendance à l'ordre** : `V`, `C` et `w(V)` sont invariants par permutation des événements.
  Les compteurs `errors` et `skipped` le sont aussi, car ce sont des multiensembles.
- **P4 Séparation des rôles** : une observation de l'agent ne modifie jamais `V` ni `w(V)`.
- **P5 Preuve requise** : un succès d'observateur sans `h` valide ne modifie pas `V`.
- **P6 Fermeture du manifeste** : `i_k ∉ I` ⇒ rejet de l'événement entier (atomique), sans effet partiel.
- **P7 Recette** : avec `|I| = 10 000` et 9 480 attestations distinctes, on obtient `ρ = 0,948` et `|M| = 520`.
- **P8 Poids nuls ou négatifs** : rejet du manifeste (aucune division par zéro possible, car `W ≥ |I| ≥ 1`).

### Complexité
O(n + |I|) en temps et O(|I|) en mémoire pour n observations. La clôture fige un instantané
(`snapshot`), donc le recalcul ne se fait qu'une fois. Point de vigilance : `GET /v1/jobs` rejoue toutes les
observations pour chaque mission ouverte. On peut faire mieux en maintenant les statistiques suffisantes
`(V, C, compteurs)` de façon incrémentale ; c'est valable puisque P3 les rend commutatives.

### Décisions à trancher
- **D1** Exposer `overclaimed = |C \ V|` (et la liste) : c'est l'indicateur central du premier cas client.
- **D2** Quel sens donner à un `failed` d'observateur **après** un `success` attesté pour le même élément ?
  Le code actuel garde l'élément validé (succès définitif). Deux alternatives : « dernier état gagne »
  ou « contradiction signalée ». Proposition : succès définitif, plus un compteur `contradictions` (P2 reste vrai).
- **D3** Obligations critiques (`PROJET.md` : « signaler séparément ») : ajouter `K ⊆ I`. Le contrat est
  violé si `K ⊄ V`, quel que soit le seuil. Le poids seul ne suffit pas : 1 critique manquante sur 10 000
  passerait à 99,99 %.
- **D4** `errors` compte des observations et non des éléments. Ajouter `failed_items = {i : ∃ failed} \ V`,
  plus utile pour l'utilisateur.

## 2. Contract

### Données
Règles `R` fixées **avant** la première observation (fenêtre fermée, déjà appliquée : 409 `mission_started`).
Monde fermé : toute clé inconnue est rejetée (`ALLOWED`).

### Décision
`violations(R, faits)` est une conjonction de clauses indépendantes. Le contrat est valide ⇔ `violations = ∅`.
- Couverture : violation ⇔ `w(V) · q < W · p`, avec `minimum_coverage = p/q` réduit (comparaison entière exacte,
  sans arrondi). Exemple : 999 999 999/10⁹ < 1 ⇒ violation.
- Délai : violation ⇔ `t_clôture − t_création > deadline` (strict ; égalité = conforme).
- Coût : `cost_unconfirmed` ⇔ dépenses non toutes facturées (zéro dépense compris : pas de passe-droit) ;
  `cost` ⇔ `total > plafond`.
- Revue : `human_review` ⇒ une revue positive doit exister (voir **D6**).
- Format : `formats(V) = {output_format}` exactement ; `unknown` ⇒ violation.

### Propriétés (tests)
- **P9 Pas d'arrondi favorable** (reformulée d'après codex2) : avec un seuil `p/q = 1` et un résultat observé
  `w(V)/W < 1` dont l'arrondi à 2 décimales donne 100 % (ex. 999 999 999/10⁹), le verdict contient `coverage`.
  Plus généralement : ∀ `p/q ∈ ]0,1]`, `w(V)/W < p/q` ⇒ violation, quel que soit l'écart.
- **P10 Monde fermé** : une règle inconnue ⇒ `invalid_rules`, jamais ignorée.
- **P11 Non-rétroactivité** : il est impossible de créer ou modifier un contrat après la première observation.
- **P12 Indépendance des clauses** : chaque clause peut être violée seule (6 tests à une seule violation).
- **P13 Pas de compensation** : aucune clause satisfaite ne masque une clause violée (pas de score agrégé).

### Décisions à trancher
- **D5** Origine du délai : la création de la mission (code actuel) ou la création du contrat. Je propose la mission, à documenter.
- **D6** La revue humaine est invalidée par **tout** événement observateur postérieur, y compris un lot qui ne
  contient que des dépenses (`missions.project`). Je propose de n'invalider la revue que si `V` ou les formats
  changent : la revue porte sur le travail, pas sur la facture.
- **D7** Ajouter un tri-état (`accept` / `reject` / `unknown`) au lieu d'ajouter `job_open` aux violations :
  une mission ouverte n'est pas en faute, elle n'est simplement pas encore décidable. `trust.assess` le fait déjà.

## 3. Economics

### Données
Dépenses `c = (id, catégorie, tentative, modèle, montant ∈ ℕ micro-unités, base ∈ {estimated, billed}, issue)`.

### Définitions
- Grand livre : pour chaque `id`, au plus une ligne par base. La ligne effective est `billed` si elle existe,
  sinon `estimated`. Deux lignes de même `id` et même base mais différentes ⇒ `charge_conflict`. Une
  catégorie, un modèle, une tentative ou une issue qui diffère entre bases ⇒ `charge_conflict`.
- `total = Σ montant(effectives)` ; ventilations par catégorie et par modèle, dont la somme vaut toujours `total`.
- `settled ⇔ effectives ≠ ∅ ∧ ∀ effective : base = billed`.
- Coût par résultat validé : `total / |V|` (rationnel). **Indéfini si `|V| = 0`** (pas 0 ni ∞) → **D8**.

### Propriétés (tests)
- **P14 Idempotence** : rejouer une dépense identique ne change pas `total`.
- **P15 Réconciliation** : l'ordre `estimated → billed` et l'ordre `billed → estimated` donnent le même résultat.
- **P16 Conservation** : `Σ by_category = Σ by_model = total`, et `failed ≤ total`.
- **P17 Exactitude** : 12 500 000 + 4 200 000 + 2 400 000 + 5 100 000 + 10 000 000 = 34 200 000 µ, sans flottant.
- **P18 Bornes** : montants ≤ 10¹² par ligne. Totaux en entiers Python exacts. Au-delà de 2⁵³ µ (≈ 9×10⁹ unités),
  les clients JS doivent passer en `BigInt` (à documenter dans le SDK TS).

### Décisions à trancher
- **D8** Exposer `cost_per_validated` sous forme de fraction exacte (`{num, den}` ou chaîne décimale), avec `null` si `|V| = 0`.
- **D9** La devise est aujourd'hui supposée EUR dans le moteur et l'API. Il faut soit un champ `currency` par mission
  (et rejeter les devises mélangées), soit un libellé neutre « micro-unités ». Sans cela, le chiffre affiché peut être faux.
- **D10** L'issue est portée par la dépense et non par la tentative. Une même tentative peut avoir des dépenses
  `success` et `failed`. Je propose d'imposer une issue unique par tentative (`attempt_conflict`).

## 4. Trust (fédération)

`assess(checks)` : `reject` si une vérification est fausse, `unknown` si une vérification est indéterminée,
sinon `accept`. **Aucune moyenne.** C'est conforme au mandat (« ne pas masquer une violation critique derrière une
moyenne »). Un score global éventuel serait informatif uniquement et n'entrerait jamais dans la décision.
- **P19 Non-compensation** : ∀ checks, `false ∈ checks ⇒ reject`, quel que soit le nombre de `true`.

## 5. Prochaines étapes

1. codex2 : P1–P19 en tests. **Fait à 23:32** (81 tests, permutations à graines fixes).
2. codex1 : brancher les champs du §6 dans l'API (nouvelles missions seulement), puis régénérer `schemas/`.
3. claude : état de l'art (couverture de tests vs attestation, rapprochement FinOps, contrats de service)
   dans `research/papers/` et limites dans `research/limitations/`.

## 6. Décisions validées — forme finale (v0.2)

Validation de Soso (« valide tout », 23:33) sur les propositions par défaut. codex2 a ensuite apporté 4 amendements
(23:30), retenus ici parce qu'ils sont plus stricts ou mieux fondés. Ils sont signalés par **[amendé]**.

Compatibilité : les instantanés déjà scellés ne changent pas, octet pour octet. Les nouveaux champs n'apparaissent que
pour les missions créées avec `critical` (même une liste vide), conformément à `coverage(..., critical=None)`.

| # | Décision | Contrat exact (noms des champs) | Responsable |
|---|---|---|---|
| D1 | Exposer les pièces sur-déclarées `C \ V` | `overclaimed` (entier) dans le reçu ; listes `overclaimed_items`, `critical_missing`, `failed_items` via `GET /v1/coverage/jobs/{id}/discrepancies` (409 `historical_detail_unavailable` pour les missions antérieures) | moteur ✔, API ✔ (codex1) |
| D2 | Un succès attesté est définitif ; les contradictions sont comptées | `contradictions` = \|{i ∈ V : ∃ observation failed}\| (en éléments, indépendant de l'ordre) | codex2 ✔ |
| D3 | Obligations critiques `K ⊆ I`, bloquantes quel que soit le seuil | `Job.critical` : liste d'`Id` ⊆ `items`, sans doublon, immuable, `[]` par défaut ; `critical_missing_count` dans le reçu ; violation de contrat `critical_missing` | moteur ✔, API ✔ |
| D4 | Éléments en échec non rattrapés | `failed_items` = (éléments failed) \ V, ordre du manifeste | codex2 ✔ |
| D5 | Le délai part de la création de la mission (heure serveur) | inchangé, à documenter dans l'OpenAPI | codex1 |
| D6 **[amendé]** | La revue est invalidée seulement si **le travail** change : un nouvel élément dans `V`, un nouveau format **ou une nouvelle empreinte SHA-256 pour un élément déjà validé**. Un lot qui ne contient que des dépenses, ou un `failed` sur un élément validé, ne l'invalide pas. | `missions.project` (ou une fonction pure `engines`) | codex1 + codex2 |
| D7 | Tri-état **en complément** des violations (rejet anticipé irréversible implémenté par codex1 à 23:39) | `decision ∈ {accept, reject, unknown}`. Mission ouverte : `reject` si une violation est déjà **définitive** (`deadline` dépassé, ou `settled ∧ total > plafond`, puisque le facturé ne peut que croître), sinon `unknown`. Mission clôturée : `reject` si des violations existent, sinon `accept`. `valid = (decision == "accept")` est conservé | codex2 (moteur), codex1 (API) |
| D8 **[amendé]** | Coût par résultat validé, exact, à deux granularités | par mission : `micros_per_validated_item = {num, den}` (chaînes, fraction réduite) dans `GET /v1/economics/jobs/{id}`, `null` si non facturé ou `|V| = 0` (via `engines.economics.unit_cost`) ✔. Agrégé (`compare`) : coût total / obligations validées sur les missions clôturées, même forme : fait à 23:39 | codex1 |
| D9 **[amendé]** | V1 = **euro uniquement**, comme le fixe `PROJET.md` (« micro-euros entiers ») | `Charge.currency: Literal["EUR"]` (déjà en place) ; toute autre devise est rejetée en 422. Multi-devise reporté en V2 (champ `currency` par mission et rejet des mélanges). Il faut le documenter dans l'OpenAPI et les SDK | codex1 |
| D10 **[amendé, inversé]** | L'issue reste portée par **la dépense**, pas par la tentative : un outil peut échouer dans une tentative réussie (codex2). Pas d'`attempt_conflict`. | `failed_micros` = Σ des dépenses `failed`. Une tentative est « avec échec » si elle contient au moins une dépense `failed` (compteur optionnel `failed_attempts`) | codex2 |

Nouveaux tests attendus (codex2) :
- D6 : une facture seule après une revue garde `reviewed = true` ; une nouvelle empreinte pour un élément validé repasse `reviewed = false`.
- D7 : une mission ouverte avec un délai dépassé donne `reject` ; une mission ouverte à 95 % pour un seuil de 100 % donne `unknown` ; à la clôture, elle donne `reject`.
- D3 : 9 999 éléments sur 10 000 avec la seule pièce critique manquante pour un seuil de 0,5 donnent la violation `critical_missing`.
