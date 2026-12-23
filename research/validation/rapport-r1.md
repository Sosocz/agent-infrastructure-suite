# Contre-expertise R1–R10 — rapport de validation indépendant

15 décembre 2026, 00:35 · agent `claude` · moteurs `backend/engines` 1.1.0 · aucun déploiement, aucune publication.

Objet : vérifier les propositions R1–R10 de ChatGPT (`research/r1/reference/ais_rd_specification.md`) et leur
implémentation par codex1. Les conclusions de ChatGPT et de codex1 ne sont pas tenues pour acquises. Chaque oracle
est écrit à partir de la spécification, sans réutiliser les générateurs du programme de référence. Les graines, les
formes de graphes et les distributions diffèrent : étiquettes mélangées, poids non uniformes jusqu'à 10⁹, conflits,
cycles, nœuds non déterministes.

## 1. Synthèse

| Verdict | Propositions |
|---|---|
| Correct, implémentation conforme | R1, R2 (bornes), R4, R4b, R6, R7, R8, R9, R10 |
| **Défaut confirmé** | **F1** : un `reject` anticipé de mission ouverte (R2/R3) peut s'inverser. Confirmé sur le moteur **et** sur l'API réelle |
| Correct mais améliorable à garanties égales | R5 : la borne de Hoeffding est 1,4 à 5,3 fois plus large que Clopper–Pearson sous la même borne d'union |
| Hypothèse à rendre explicite dans l'API | R7/R10 : le déterminisme des tâches. Sans lui, une sortie réutilisée diffère d'un recalcul dans 392 cas sur 721 |
| Originalité scientifique démontrée | **Aucune** à ce stade (§5). Chaque brique a une antériorité vérifiée |

Le programme de référence de ChatGPT, lancé sans ZIP, redonne exactement `ais_rd_results.json` : 4 368 / 500 / 1 000,
`exact_numeric_regression: true` et `[0, 0.3088138339478868]`. Cela reproduit seulement leurs propres tests. Le reste de ce
rapport repose sur les oracles indépendants.

## 2. Résultats reproductibles

Commande : `.venv/Scripts/python research/validation/oracles.py`, depuis la racine, en environ 5 s.
Sortie : `research/validation/results.json`. Le résultat est identique pour `PYTHONHASHSEED` = 1, 2 et 3 : empreinte du
JSON hors durées `496be40d32a98cd7`. La graine 20261215 est distincte de 1703 et 2911. Les empreintes SHA-256 des
sources des moteurs sont enregistrées dans le JSON.

| Oracle | Cas | Désaccords | Méthode indépendante |
|---|---:|---:|---|
| Bornes de couverture R2 | 3 000 instances, 24 000 décisions de seuil | 0 | États dérivés des événements bruts, puis énumération exhaustive des mondes (2^\|U\|) |
| Invariance R1/R3 (ordre, lots, doublons) | 3 000 | 0 | Permutation et re-découpage des lots, ajout de doublons |
| Coûts R4 (bornes, budget, complétude) | 2 000 flux, tous les préfixes | 0 | Vérité terrain : toutes les factures finales |
| Plan d'inspection R4b | 1 500 | 0 | Deux oracles : force brute sur les sous-ensembles et DP par dictionnaire sans PGCD |
| Fermeture et plan R7 | 800 DAG, 800 cycles injectés | 0 | Fermeture transitive de Warshall ; contrôle d'ordre topologique |
| Revalidation R10 (sûreté) | 800 | 0 | Double exécution simulée, sorties = SHA-256(config, sorties des parents) |
| Tolérance R8 | 20 000 paires | 0 | `Decimal` exact à 6 000 chiffres, paires à ±1 ulp de la frontière, entiers jusqu'à 2¹⁰²², sous-normaux |
| Bornes de cohorte R5 | 4 × 600 trajectoires × 1 000 essais | 0 | Monte-Carlo, Clopper–Pearson par bissection sur la loi binomiale exacte |
| Merkle R6 | 700 arbres, 3 412 contrôles négatifs | 0 | MTH et PATH récursifs de RFC 9162 §2.1.1 et §2.1.3.1 ; vérificateur §2.1.3.2 recodé |
| Trust R10 (Kleene) | 2 363 | 0 | Table exhaustive 3^k (k ≤ 5), monotonie par raffinement (1 094), profils |
| CheckGraph incrémental R10 | 7 500 mises à jour sur 300 DAG | 0 | Évaluation récursive indépendante |
| Expiration bitemporelle R9 | 5 500 | 0 | Horodatages POSIX, fuseaux de −14 h à +14 h, bornes TTL exactes, intervalles semi-ouverts |
| FailureBank (rang, risque) | 2 399 | 0 | Jaccard en `Fraction`, moments exacts de la loi Beta |
| Contract V1 (seuil) | 4 664 | 0 | Comparaison rationnelle |

Total : environ 75 000 cas, plus 2 400 trajectoires Monte-Carlo et 3 412 contrôles négatifs ; 0 désaccord avec les moteurs. Les écarts ci-dessous viennent de **propriétés** (monotonie,
hypothèses), pas d'erreurs de calcul.

## 3. Analyse par proposition

### R1 — équivalence observationnelle
- **Énoncé.** Si O(x) = O(y), tout vérificateur déterministe rend le même verdict. L'abstention vaut `unknown`. Un
  vérificateur aléatoire n'y gagne rien.
- **Hypothèses.** O est la seule entrée de V, sans état caché ni canal annexe. Les observateurs sont honnêtes et compétents
  (hypothèse non vérifiable par le moteur).
- **Verdict : correct.** La preuve est immédiate (V est une fonction de O). Pour le cas aléatoire : même loi de sortie sur
  x et y, donc pas de réponse correcte sur les deux avec probabilité > 1/2.
- **Contrôle.** Les sorties de Coverage sont invariantes par permutation, re-découpage et duplication des événements :
  0 écart sur 3 000 instances.
- **Originalité : aucune.** C'est un argument d'indiscernabilité classique. AURA pose le même principe : un certificat
  fondé sur l'état final « must explicitly state its observation boundary » (AURA, §VI).

### R2 — bornes de couverture et seuil trivalent
- **Énoncé.** L = Σ_P w / W, H = 1 − Σ_F w / W. `pass` si L ≥ τ, `fail` si H < τ, sinon `unknown`.
- **Verdict : correct et serré si les inconnues sont libres.** L'oracle énumère tous les mondes compatibles, et min/max
  sont égaux exactement à (L, H) sur 3 000 instances, conflits et empreintes invalides compris. Les seuils sont comparés
  en rationnels exacts, y compris `0.333333333` et `0.000000001`.
- **Limites.**
  - Bornes conservatrices si les obligations sont corrélées : c'est connu et documenté.
  - **Ni L ni H ne sont monotones** quand on ajoute des preuves. Sur 23 853 ajouts aléatoires, L baisse 1 854 fois
    (un élément vérifié devient conflit) et H monte 725 fois (un élément impossible devient conflit).
  - « Incrémental O(1) » : le moteur recalcule en O(N+E) à chaque lecture. C'est un écart spec/implémentation sans
    conséquence de correction.
- **Défaut F1 (confirmé).** `missions.evaluate()` traite `threshold_state == "fail"` et
  `critical ∩ impossible_items ≠ ∅` comme **irréversibles** pour une mission ouverte. Ils ne le sont pas.
  - Contre-exemple minimal : poids {a:1, b:1}, τ = 1, critical = [a].
  - Moteur : un observateur déclare `a: impossible_for_epoch` → seuil `fail`. Il fournit ensuite une preuve `success`
    pour `a` → `conflicts=[a]`, `impossible_items=[]`, seuil `unknown`.
  - API réelle (`research/validation/e2e_f1.py`, sortie `e2e_f1.json`) : report `reject` puis `unknown` ; certificat
    `reject` puis `pending`. La deuxième preuve est acceptée (HTTP 200).
- **Corrections proposées à codex1.**
  - (a) Rendre `impossible_for_epoch` absorbant à l'ingestion : 409 sur une preuve ultérieure de la même époque, et
    inversement. H devient alors non croissant.
  - (b) Ou limiter l'irréversibilité à `deadline` et au facturé > plafond.
  - Test de non-régression : la séquence ci-dessus ne doit jamais donner `reject` puis `unknown`.
- **Antériorité.** Même principe que les réponses certaines et possibles sur bases incomplètes (Imieliński & Lipski,
  JACM 31(4), 1984). Pour une somme pondérée, c'est de l'arithmétique d'intervalles élémentaire. **Originalité : aucune.**

### R3 — contrat trivalent, union d'événements, clôture
- **Verdict : correct pour l'ensemble d'événements** (ACI vérifié, cf. R1) **; la décision n'est pas monotone.** C'est
  exactement le cadre de CALM : une sortie non monotone exige une coordination (Hellerstein & Alvaro, arXiv 1901.01930).
  Le système respecte ce point pour `accept`, possible seulement après clôture. Il le viole pour le `reject` anticipé :
  c'est F1.
- **Originalité : aucune.**

### R4 — coût : plancher, plafond, complétude du livre
- **Verdict : correct.** Sur 2 000 flux et tous leurs préfixes :
  - le plancher est égal à la somme des facturés, ne dépasse jamais la vérité et ne décroît jamais ;
  - `fail` ne s'inverse jamais (0) ;
  - aucun faux `pass` ni faux `fail` ;
  - `ledger_complete` et le plafond sont exacts.
- **Hypothèses.** Facture définitive, non négative et immuable (un conflit est rejeté). Chaque source déclare toutes ses
  charges avant `reconciliation=final` ; l'API refuse ensuite toute charge (`ledger_source_closed`). EUR seulement.
- **Limites.** Avoirs et remboursements impossibles : ils casseraient la monotonie du plancher. Une estimation ne borne
  rien.
- **Originalité : aucune.**

### R4b — coût minimal de la vérification restante
- **Verdict : exact.** 1 500 cas (mandatory, coûts nuls, poids multiples de 1 000 pour exercer la réduction par PGCD) :
  coût égal aux deux oracles, ensemble valide, sans doublon, critiques incluses, infaisable ⇒ `None`.
- **Contre-exemple glouton confirmé.** D = 10 ; A(9, 5), B(5, 4), C(5, 4). Glouton par coût/poids : A+B = 9.
  Moteur : B+C = 8.
- **Complexité mesurée.** n = 200 et D = 9 000 en 0,29 s. Garde de 2·10⁶ cellules : n = 300, D = 7 142 → `inspection_limit`.
- **Hypothèses fortes.** Inspections toutes concluantes, prix fixes et indépendants, aucun prérequis. Le résultat est un
  **plancher optimiste**. `exceeds_contract_even_at_lower_bound` n'est valide que si les prix sont eux-mêmes des
  minorants. Le libellé `status: "optimistic"` est correct.
- **Comparaison avec CERA (AURA, vérifiée).** Objectifs différents. CERA choisit des sondes adaptatives pour un coût
  **espéré** sur des mondes candidats a priori. Son score est heuristique et sans garantie d'optimalité.
  - AURA, Table III (coût modélisé moyen, 48 gabarits) : sous un a priori uniforme, CERA 3,19 contre exact 3,17 et
    glouton 4,32 ; sous `clean_90`, glouton 8,41 bat CERA 9,12.
  - R4b est un optimum déterministe et non adaptatif d'une autre quantité : le coût minimal si tout réussit.
  - La théorie adaptative de référence est SBFE (Deshpande, Hellerstein & Kletenik, arXiv 1303.0726).
  - Les coûts annoncés ne sont donc pas comparables. **Originalité : aucune** (DP de sac à dos couvrant classique).

### R5 — risque d'échec par cohorte
- **Verdict : valide mais très conservateur.**
  - La forme logarithmique du moteur égale √(log(2/α_n)/(2n)) avec α_n = 6α/(π²n²) (écart < 10⁻¹²).
  - Monte-Carlo, 600 trajectoires de 1 000 essais par p ∈ {0,01 ; 0,05 ; 0,2 ; 0,5} : **0 sortie** de l'intervalle
    simultané, pour α = 0,05.
- **Amélioration à garantie identique (C5).** Remplacer le rayon de Hoeffding par l'intervalle de Clopper–Pearson au
  niveau α_n pour chaque n. C'est la même borne d'union, chaque intervalle a une couverture ≥ 1 − α_n, donc la garantie
  simultanée reste ≥ 1 − α.

  | Observé | Hoeffding (moteur) | Clopper–Pearson, même α_n | Wilson à n fixe (non simultané) |
  |---|---|---|---|
  | 5/100 | [0 ; 0,3088] | [0,0019 ; 0,2255] | [0,0215 ; 0,1118] |
  | 0/100 | [0 ; 0,2588] | [0 ; 0,1254] | [0 ; 0,0370] |
  | 50/1000 | [0 ; 0,1449] | [0,0204 ; 0,0983] | [0,0381 ; 0,0653] |
  | 0/1000 | [0 ; 0,0949] | [0 ; 0,0178] | [0 ; 0,0038] |

  Les séquences de confiance de Howard et al. (Ann. Statist. 49(2), 2021, arXiv 1810.08240) sont une autre voie. Elles
  ne sont pas mesurées ici : aucune revendication.
- **Wilson : avertissement.**
  - En regardant à chaque n, la non-couverture simultanée vaut 38 % à 49 %, pour 5 % nominaux.
  - À n fixe, la couverture exacte de Wilson descend à 0,9048 (n = 100, p = 0,999).
  - `wilson_95` est donc une approximation, à ne jamais utiliser en suivi séquentiel.
- **Zéro échec.** 1 − 0,05^(1/N) est exactement la borne de Clopper–Pearson unilatérale à 95 % (N = 10, 100, 1 000 :
  égalité à 10⁻⁸).
- **Hypothèses.** Bernoulli i.i.d. de p constant ; cohorte définie avant les données ; tous les essais déclarés.
- **Originalité : aucune.**

### R6 — empreintes en flux, preuves d'inclusion
- **Verdict : conforme à RFC 9162.**
  - Racine et chemins **octet pour octet identiques** au MTH et au PATH de la RFC : 700 arbres, blocs de 1 à 7 octets,
    découpages de flux aléatoires, flux vide.
  - Le vérificateur §2.1.3.2 (recodé d'après le texte de la RFC) accepte tous les chemins du moteur.
  - 3 412 falsifications refusées : hash modifié, chemin inversé ou allongé, mauvais index, bloc altéré, arbre agrandi.
- **Limites.**
  - La racine doit venir d'une source de confiance ; aucune signature.
  - JCS (RFC 8785, vérifiée) trie les clés en unités UTF-16 et impose des nombres IEEE 754. `json.dumps(sort_keys=True)`
    diffère pour les clés hors BMP. La restriction de codex1 (manifeste sans nombres, clés ASCII) est donc nécessaire.
  - Licences SPDX (vérifié) : « Declared » est déclarée par l'auteur ; « Concluded » est l'analyse du créateur du document.
- **Originalité : aucune.** AER-1 utilise aussi une racine de Merkle sur des reçus d'étapes.

### R7 — fermeture d'invalidation et reprise
- **Verdict : correct.**
  - `descendants` est égal à la fermeture de Warshall sur 800 DAG à étiquettes mélangées.
  - Les 800 cycles injectés (boucles propres comprises) sont refusés.
  - `plan` rend un ordre topologique valide, les tâches prêtes et les résultats requis exacts.
- **Conservatisme mesuré.** Sans coupure anticipée, 1 319 tâches sont rejouées, contre 839 au minimum quand une
  modification cosmétique ne change pas la sortie (+57 %). Ce surcoût est sûr. La notion de minimalité vient de
  *Build systems à la carte* (Mokhov, Mitchell & Peyton Jones, ICFP 2018 ; vérifiée). Le moteur correspond à des traces
  vérifiantes sans coupure anticipée.
- **Originalité : aucune.**

### R8 — comparaison numérique exacte
- **Verdict : correct.** 20 000 paires adverses, 0 écart avec `Decimal` exact. Non-transitivité attendue :
  0≈1 et 1≈2, mais pas 0≈2, avec `abs_tol = 1`.
- **Piège utilisateur.** `compare([1.0], [1.1], abs_tol=0.1)` → **hors tolérance**, car le binaire de 1,1 − 1,0 vaut
  0,10000000000000009, plus que 0,1000000000000000055. Ce comportement est conforme au contrat (valeur binaire reçue).
  Les chaînes décimales sont désormais acceptées (vérifié) : les SDK devraient les envoyer par défaut.
- **TOST** (Lakens 2017, vérifié) : absent du moteur. Le résultat stochastique reste descriptif. Il ne faut pas le
  présenter comme un test d'équivalence.
- **Originalité : aucune.**

### R9 — validité bitemporelle
- **Verdict : correct** sur 5 500 cas (fuseaux, TTL exact, avenir, invalidation prioritaire, intervalles [début, fin)).
- **Hypothèse.** La liste d'événements est triée par instant d'enregistrement. Le moteur prend l'ordre de la liste, pas
  `at`. L'API ajoute sous verrou avec l'heure serveur, donc l'hypothèse est tenue.
- **Écart de nommage avec la spec** : `invalidated/future/expired/revalidate/valid/unknown` contre
  `revoked/expired/source_changed/unknown/valid_under_policy`. Fournir la correspondance dans la doc.
- **Antériorité** (vérifiée) : Jensen & Snodgrass, *Semantics of Time-Varying Information*, 1996 (temps valide et temps
  de transaction). **Originalité : aucune.**

### R10 — confiance trivalente et revalidation incrémentale
- **Verdict : correct sous hypothèses.**
  - Conjonction de Kleene exacte et monotone par raffinement.
  - Ensemble obligatoire vide ⇒ erreur `no_required_checks`, comme spécifié.
  - `CheckGraph` est égal au recalcul complet sur 7 500 mises à jour, avec 22 614 nœuds visités pour 9 549 changements.
- **Limite principale : le déterminisme.** Avec un seul nœud non déterministe (même empreinte, sortie différente) :
  - dans 392 cas sur 721, `revalidate` déclare réutilisable une sortie qu'un recalcul complet produirait autrement ;
  - « incrémental = complet » n'est donc vrai que pour des prédicats déterministes et un graphe exhaustif, comme le dit
    ChatGPT ;
  - **Correction proposée :** un drapeau `deterministic` par tâche. Pour une tâche non déterministe, l'état devient
    « résultat enregistré réutilisé » et non « équivalent au recalcul », ou bien elle est revalidée d'office.
- **Originalité : aucune.**

### Défauts mineurs
- **F2 (robustesse).** `certification.plan` appelle `Fraction(minimum_coverage)` sans `str()`.
  - Aujourd'hui sans effet : Pydantic sérialise le `Decimal` en `"0.9"`.
  - Si un flottant y entrait, `Fraction(0.9) × 100` donnerait un déficit arrondi à 91 au lieu de 90.
  - Correction : `Fraction(str(x))`, comme dans `contract.verdict` et `coverage.threshold`.

## 4. Tableau hypothèse / preuve / oracle / métrique / contre-exemple / statut

| # | Hypothèse | Preuve | Oracle | Métrique | Contre-exemple | Statut |
|---|---|---|---|---|---|---|
| R1 | O est la seule entrée de V | Fonction de O | Invariance ordre/lots/doublons | 0/3 000 | — | Validé |
| R2a | Inconnues libres ⇒ bornes serrées | Mondes extrêmes réalisables | Énumération 2^\|U\| | 0/3 000 et 0/24 000 | — | Validé |
| R2b | L et H monotones avec les preuves | — | Ajouts successifs | L ↓ 1 854, H ↑ 725 sur 23 853 | {a:1,b:1}, impossible puis preuve | **Réfuté** |
| R3 | `reject` anticipé définitif | — | Moteur et API réelle | `reject` → `unknown` | Idem | **Défaut F1** |
| R4 | Factures définitives ≥ 0 | Somme de minorants | Vérité terrain | 0 faux pass/fail, 0 inversion | Avoirs (hors modèle) | Validé |
| R4b | Inspections concluantes, prix fixes | DP 0/1 décroissante | Force brute + DP dict | 0/1 500 | Glouton 9 > optimum 8 | Validé (plancher optimiste) |
| R5 | Bernoulli i.i.d., cohorte fixe | Hoeffding + union | Monte-Carlo, CP exact | 0 sortie sur 2 400 ; CP 1,4 à 5,3× plus étroit | — | Validé, améliorable (C5) |
| R5w | Wilson à 95 % | Approximation | Couverture exacte, suivi | min 0,9048 ; 38–49 % en suivi | p = 0,999, n = 100 | Approximation, à étiqueter |
| R6 | Racine de confiance | RFC 9162 | MTH/PATH/§2.1.3.2 recodés | 0/700, 3 412 négatifs refusés | — | Validé |
| R7 | DAG exhaustif | Induction sur les chemins | Warshall | 0/800, 800 cycles refusés | — | Validé (non minimal : +57 %) |
| R8 | Valeur reçue exacte | Arithmétique rationnelle | Decimal 6 000 chiffres | 0/20 000 | 1,0 contre 1,1, abs 0,1 | Validé, piège à documenter |
| R9 | Événements triés par enregistrement | Définition | Horodatages POSIX | 0/5 500 | — | Validé |
| R10 | Prédicats déterministes | Induction topologique | Récursion indépendante, double exécution | 0/7 500 ; 392/721 sans déterminisme | Nœud non déterministe | Validé sous hypothèse |

## 5. État de l'art vérifié et différenciation

Toutes les sources ci-dessous ont été ouvertes et lues le 15/12/2026. AURA a été lu en texte intégral via le PDF.

| Réf. | Source vérifiée | Garantie | Ce qu'AIS ajoute, à vérifier |
|---|---|---|---|
| S7 | AURA, S. Datta, IJERT 15(10), oct. 2026 | Verdict PASS/FAIL/UNCERTAIN sur observations liées à des époques ; conflits ⇒ incertitude ; hashes = intégrité, pas authentification. CERA : choix heuristique de sondes, sans garantie | Bornes numériques exactes, plancher de coût, livre de coûts par source. Non trouvés dans le texte lu d'AURA |
| S8 | *Proof of Execution*, Rhodes & Kang, arXiv 2607.05397 (avr. 2026) | Validité sous hypothèses cryptographiques et de déploiement ; autorisation et rejeu ; prototype mono-nœud | AIS ne médiatise pas les actions. Il n'offre donc pas cette garantie |
| S9 | AER-1, B. Zambo, draft-zambo-aer1-25, 22/10/2026, Informational | Reçu par appel d'outil, chaîne de hashes, racine de Merkle ; pas de preuve de vérité ni d'identité | AIS décide ; AER-1 enregistre |
| S10 | APAS 0.4.0-draft, 12/08/2026 | Niveaux L1–L4 ; PROV-DM, in-toto, DSSE, RATS | Pas de décision ni de coût dans APAS |
| S2 | *Build systems à la carte*, ICFP 2018 | Minimalité, traces vérifiantes et constructives, coupure anticipée | R7 = traces vérifiantes sans coupure |
| S19 | *Differential dataflow*, CIDR 2013 | Calcul incrémental avec itération imbriquée | Non utilisé |
| S3 | PROV-DM, Recommandation W3C, 30/04/2013 | Modèle Entity/Activity/Agent | Correspondance possible des événements |
| S6 | in-toto 1.0.0 | Disposition signée, liens signés par fonctionnaire | AIS n'a pas de signature (R13 à venir) |
| S4/S5 | RFC 9162 (Experimental, remplace 6962), RFC 8785 (Informational) | Voir R6 | — |
| S11 | CALM, arXiv 1901.01930 | Monotonie ⇔ pas de coordination | Explique F1 |
| S12 | SBFE, arXiv 1303.0726 | Approximations à coût espéré | Référence pour un futur R11 adaptatif |
| S13 | Howard et al., arXiv 1810.08240 / AoS 2021 | Séquences de confiance | Alternative à C5 |
| S14 | Lakens 2017, SPPS 8(4), doi 10.1177/1948550617697177 | TOST | Absent du moteur |
| S15 | *AI Agents That Matter*, Princeton | Évaluer coût et exactitude ensemble | Motive R4b |
| S16 | OpenCheckpoint A2A (spéc. v0.1) ; HandoffBench-AAAI (annotations LLM, pas humaines) | Passation d'état entre agents | Motive Transfer ; jeux non validés humainement |
| S17 | SPDX 2.3.1 §7.13/§7.15 | Concluded ≠ Declared | Voir R6 |
| S18 | Jensen & Snodgrass, 1996 | Bitemporalité | Voir R9 |
| S20 | Poblete, Cravero & Diaz, *Electronics* 15(21) 5135, nov. 2026 | Étude de cas unique, F1 0,9988 | Pas de garantie formelle |

Réserve : pour AER-1, l'absence de signature et de JCS vient d'un résumé, pas d'une lecture mot à mot.

**Différenciation.** Aucune brique n'est nouvelle. La seule contribution candidate est la combinaison, dans une même
décision, de trois quantités sous des hypothèses communes : (1) bornes exactes certain/possible, (2) plancher du coût de
vérification restant, (3) ensemble réutilisable. Pour la revendiquer, il faudrait une expérience à garanties égales :
- **référence :** recalcul complet et verdict trivalent de type AURA, sur les mêmes scénarios ;
- **mesure :** coût de vérification et travail rejoué ;
- **condition :** zéro décision définitive erronée des deux côtés.

Cette expérience n'est pas faite. **Aucune originalité n'est revendiquée.**

## 6. Messages utilisateur proposés (spec §12)

- **Inconnu.** « Preuves insuffisantes pour décider. Couverture prouvée : 90 % ; maximum encore possible : 100 %. Seuil :
  95 %. Il manque des preuves pour 10 obligations. »
- **Conflit.** « Deux preuves différentes pour la même obligation. Elle est comptée comme inconnue jusqu'à résolution. »
- **Refus anticipé** (après correction de F1). « Le seuil ne peut plus être atteint : le maximum possible est 50 %. »
  Ce message n'est à afficher que si l'état est réellement définitif.
- **Niveaux de preuve.** `computed` : recalculé par AIS. `attested` : observé par un observateur indépendant.
  `declared` : affirmé par l'agent ou le client, non vérifié.
- **Coût incomplet.** « Coût connu : 34,20 € au minimum. Coût total inconnu : 2 sources n'ont pas clos leur relevé. »
- **Plan d'inspection.** « Coût minimal si toutes les vérifications réussissent : 8 €. Ce n'est pas une garantie
  d'acceptation. »
- **Statistique.** « Taux d'échec ≤ 22,5 % avec 95 % de confiance valable à tout moment (cohorte fixe, essais
  indépendants). » Si C5 n'est pas adopté, utiliser 30,9 %.

## 7. Transmis à codex1

Messages dans `coord/claude.md` :
- 00:27 — F1 avec deux corrections au choix ;
- 00:30 — F1 confirmé sur l'API ;
- message suivant — C5, déterminisme R10, F2, piège R8, nommage R9.
