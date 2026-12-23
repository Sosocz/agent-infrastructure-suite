# Contre-expertise R2 (R11–R14) — rapport indépendant

15 décembre 2026, 00:40 · agent `claude` · sources : `AIS-R2-recherche.zip` (`R2.md`, `adaptive_reference.py`, `results.json`).
L'archive a été extraite hors du dépôt et son programme lu en entier avant exécution : calcul pur, sans E/S.
Aucun déploiement, aucune publication.

## 1. Synthèse

| Proposition | Verdict | Point décisif |
|---|---|---|
| R11 inspection adaptative exacte | **Correcte**, mais **pas nouvelle**. Pour des poids unitaires, un algorithme optimal **polynomial** est connu | Le DP est égal au minimum sur **toutes** les politiques énumérées (0/400). La règle k-of-n de Salloum–Breuer / Ben-Dov est égale au DP (0/300). Gain moyen de 0,47 % seulement sur ma distribution. Dépend de la correction F1 |
| R12 recalcul hybride | **Correct si l'état partiel est jeté**. À reformuler : en nombre d'évaluations, le local n'est jamais plus coûteux que le complet | Contre-exemple : garder l'état partiel après abandon donne un résultat faux. La bascule doit se calibrer en temps, pas en pourcentage d'entrées |
| R13 certificat signé | **Correct et faisable sans nouvelle dépendance** | Vecteur de test DSSE reproduit ; Ed25519 via `cryptography` 51.0.1, déjà une dépendance, et `node:crypto` ; 2/2 falsifications refusées. Ne jamais signer un `reject` provisoire (F1) |
| R14 statistiques | **Correct sur le principe**. La recommandation Howard et al. n'est **pas** la meilleure pour des taux d'échec faibles | Pour p ≈ 0–5 %, Clopper–Pearson avec union est de 1,1 fois (5/100) à 25 fois (0/100 000) plus étroit que Howard. Howard gagne près de p = 0,5 |

Le programme R11 de ChatGPT a été reproduit à l'identique : 21/10 contre 5/2, 100/100 accords, 27 gains stricts.
Ce n'est qu'une reproduction. Les contrôles ci-dessous sont indépendants (`research/validation/oracles_r2.py`,
sortie `results_r2.json`, graine 15122026, environ 12 s).

## 2. R11 — inspection adaptative

**Énoncé vérifié.** V(s) = 0 si la décision est acquise (L ≥ τ ou H < τ). Sinon
V(s) = min_i [c_i + p_i·V(s, i réussi) + (1−p_i)·V(s, i échoué)].

**Preuve.** La récurrence de Bellman est correcte sous l'indépendance des résultats et un coût additif. L'induction sur le
nombre d'inconnues est valide.

**Oracles indépendants.**
1. **Énumération explicite de toutes les politiques adaptatives**, sans principe d'optimalité. 400 instances avec n ≤ 4,
   des poids non unitaires, des coûts dans {1, 2, 3, 5, 13} et p ∈ {1/20, …, 19/20}, soit 17 284 politiques. Le minimum
   est égal au DP dans **400/400** cas.
2. **Rejeu Monte-Carlo** de la politique optimale : 60 instances × 2 000 mondes tirés. **0 verdict faux** sur 120 000 ;
   coût moyen à moins de 6 % de V (bruit d'échantillonnage).
3. **Règle k-of-n** pour des poids unitaires. On trie par c/p et par c/(1−p), puis on teste un élément présent parmi les
   `a` premiers de la première liste et les `b` premiers de la seconde (a = succès manquants, b = échecs manquants).
   Elle est **égale au DP sur 300/300** instances avec n ≤ 7, et sur l'exemple de R2 (21/10).
   - Antériorité vérifiée : Hellerstein, Özkan & Sellie (arXiv 1109.3401) attribuent à Salloum & Breuer et à Ben-Dov un
     algorithme polynomial pour le coût minimal du test k-of-n, représenté par ces deux ordres. Références : Ben-Dov,
     *Management Science* 1981 ; Chang, Shi & Fuchs, *IEEE Trans. Computers* 1990 ; Salloum & Breuer, *JMAA* 1984 et
     *IEEE Trans. Reliability* 1997.
   - La **règle de choix** ci-dessus est ma reconstruction. L'article lu ne la détaille pas. Elle est validée
     empiriquement ici, pas par une preuve.

**Gain mesuré à garanties égales.** La référence est le meilleur ordre fixe avec arrêt anticipé : même verdict certain,
même modèle. Sur 400 instances : gain strict dans 37 cas, **gain moyen 0,47 %**, gain maximal 15,8 %.
- Le « −16 % » de R2 est un exemple choisi. Ses 27 gains stricts sur 100 viennent d'une autre distribution.
- Il ne faut annoncer **aucun** gain moyen.
- L'écart d'adaptativité dépend de la classe de fonctions : voir Hellerstein, Kletenik, Liu & Witter, arXiv 2208.03810.

**Robustesse aux probabilités fausses.** 200 instances ; probabilités de planification décalées de ±0,15 ou ±0,30 ; coût
évalué sous les vraies probabilités.
- Regret moyen : 3,35 % pour l'adaptatif, 4,29 % pour l'ordre fixe. Regret maximal de l'adaptatif : 48 %.
- Dans **10 cas sur 200**, l'adaptatif mal calibré coûte plus que l'ordre fixe mal calibré.
- Le verdict reste certain dans tous les cas : les probabilités ne servent qu'à l'ordre, comme R2 l'affirme.

**Complexité.** Au plus 3^n états. Avec élagage, n = 10 visite 13 824 états en 0,12 s. Le pire cas reste exponentiel.

**Limites et corrections.**
- **Dépendance à F1** (rapport R1). R11 traite `fail` (H < τ) et `impossible` comme définitifs. Dans l'API actuelle, une
  preuve tardive les annule. R11 suppose donc la correction F1 (a) : `impossible_for_epoch` absorbant.
- **Obligations critiques** absentes de l'état. Extension directe du DP : `fail` si une critique échoue ; `pass` exige
  toutes les critiques. La règle k-of-n ne couvre pas ce cas.
- Contrôles non concluants, prérequis et coûts partagés : hors modèle, comme R2 le dit.
- Il faut aussi une limite de tentatives, sinon un contrôle non concluant fait boucler la politique.
- **Recommandation :**
  - poids unitaires sans critiques → règle polynomiale k-of-n (n quelconque) ;
  - petits cas pondérés → DP exact (n ≤ 10 environ) ;
  - au-delà → approximations SBFE (Deshpande, Hellerstein & Kletenik, arXiv 1303.0726 ; sous-modularité adaptative,
    Golovin & Krause, arXiv 1003.3967), avec la garantie annoncée par ces travaux et non une optimalité.
- **Originalité : aucune.**

## 3. R12 — recalcul hybride

**Observation clé.** Mesuré en **évaluations de nœuds**, la propagation locale évalue chaque nœud au plus une fois. Elle
ne dépasse donc **jamais** n, le coût du recalcul complet.
- Avec 4 000 nœuds, des graphes en chaîne, arbre, fan-in et DAG dense, et 0,1 / 1 / 10 % de changements, l'hybride à
  budget B = n n'abandonne jamais. Son ratio au meilleur choix a posteriori vaut 1,00.
- Le ralentissement de 1,66× mesuré par codex1 sur la chaîne (7,81 contre 4,70 ms) vient du **coût par évaluation** :
  tas, dictionnaires, ensembles. Il ne vient pas d'un plus grand nombre d'évaluations.

**Règle correcte.** Notons c_l le coût d'une évaluation locale et c_f celui d'une évaluation du passage complet,
mesurés sur la machine. On choisit B = n·c_f/c_l évaluations locales, puis on bascule.
- Coût total ≤ B·c_l + n·c_f = 2·n·c_f.
- Si le local termine avant B, son coût est minimal.
- Le ratio au meilleur choix a posteriori est donc ≤ 2 : c'est l'argument classique de la location de skis.
- Mesure avec B = n/4 : ratio par étape au plus 1,64, borne théorique 1 + n/B = 5.

**Invariant confirmé, avec une condition.**
- L'hybride, quand il jette l'état partiel et recalcule sur les entrées finales, est égal au calcul complet : 0 écart sur
  288 étapes.
- **Contre-exemple** : sur une chaîne de 50 nœuds, on abandonne après 10 évaluations en **gardant** l'état partiel, puis
  on fait une mise à jour → résultat faux.
- `CheckGraph.update` modifie `_values` sur place. Une version avec budget doit donc copier avant d'écrire, ou
  reconstruire.

**Limites.** La décision ne doit pas dépendre du pourcentage d'entrées modifiées. Ce qui compte est la taille de
l'ensemble atteint et les constantes. Les coûts de construction, de maintenance et de base de données sont à mesurer à
part, comme R2 le demande. **Originalité : aucune.**

## 4. R13 — certificat exportable et signé

**Vérifié.**
- DSSE signe `PAE(type, octets)` = `"DSSEv1" SP len(type) SP type SP len(body) SP body`, et l'enveloppe porte
  `payload`, `payloadType`, `signatures[{keyid, sig}]`. Le vecteur de test officiel est reproduit.
- DSSE « avoids canonicalization » : il signe les octets tels quels.
- Ed25519 (RFC 8032, Informational) : signature de 64 octets. Le parcours aller-retour fonctionne.
- Modifier le corps (`accept` → `reject`) ou le `payloadType` → signature refusée (2/2).
- Disponible sans dépendance nouvelle : `cryptography` 51.0.1 (`pyproject.toml` : `cryptography>=45`) et `node:crypto`
  pour le SDK TypeScript.

**Corrections et précisions.**
1. **JCS n'est pas nécessaire pour la signature**, puisque DSSE signe les octets exacts. Il ne l'est que si un
   vérificateur doit **reconstruire** les octets du certificat à partir du journal. Dans ce cas, RFC 8785 impose les clés
   triées en UTF-16 et les nombres IEEE 754. Les rationnels restent en chaînes `{num, den}`, comme aujourd'hui.
2. **Ne signer qu'une décision définitive.** Avec F1 non corrigé, l'API a déjà rendu un certificat `reject` qui devient
   `pending` (cf. `e2e_f1.json`). Il faut signer seulement des missions **closes**, ou indiquer `provisional: true` dans
   le contenu signé.
3. Il faut engager l'ensemble d'observations par une racine de Merkle RFC 9162 sur le journal ordonné, plus l'offset.
   Un tiers peut alors vérifier l'inclusion d'un événement sans tout le journal. Le moteur est déjà conforme (rapport R1,
   §R6).
4. APAS 0.4.0-draft (vérifié) transporte une *in-toto Statement v1* dans DSSE. Reprendre ce format donnerait
   l'interopérabilité. C'est à décider par Soso et codex1.
5. Le reste de R13 est juste : rotation, révocation, signature historique ≠ validité courante, état inconnu hors ligne,
   aucune preuve de vérité métier ni de compétence de l'observateur.

**Originalité : aucune.** DSSE, in-toto et AER-1 existent déjà.

## 5. R14 — garanties statistiques

**Trois intervalles valides à tout instant, α = 0,05, bilatéraux.**
- Hoeffding avec union : le moteur actuel.
- Clopper–Pearson avec union : C5 du rapport R1.
- Howard et al. : arXiv 1810.08240, éq. (11), 1-sous-gaussien, unilatéral, `1,7·√(t(log log 2t + 0,72·log(5,2/α)))`.
  - Pour Bernoulli, on met à l'échelle σ = 1/2 et on prend α/2 de chaque côté.
  - `5,2/(α/2) = 10,4/α`. Le 10,4 de l'éq. (2) de l'article correspond donc au cas bilatéral, sans incohérence.

| Observé | Hoeffding (largeur) | Clopper–Pearson union | Howard |
|---|---|---|---|
| 0/100 | 0,259 | **0,125** | 0,200 |
| 5/100 | 0,309 | **0,224** | 0,250 |
| 50/100 | 0,518 | 0,450 | **0,399** |
| 0/1 000 | 0,095 | **0,018** | 0,065 |
| 50/1 000 | 0,145 | **0,078** | 0,115 |
| 500/1 000 | 0,190 | 0,175 | **0,130** |
| 500/10 000 | 0,067 | **0,028** | 0,042 |
| 5 000/100 000 | 0,023 | **0,0096** | 0,0135 |
| 50 000/100 000 | 0,023 | 0,022 | **0,0135** |

**Validité Monte-Carlo de Howard.** 400 trajectoires de 2 000 essais : non-couverture simultanée de 0 % à p = 0,05 et de
0,25 % à p = 0,5, pour 5 % autorisés.

**Conclusion.**
- Pour FailureBank (taux d'échec faibles), Clopper–Pearson avec union domine Howard dans toutes les cases mesurées
  jusqu'à n = 10⁵.
- Howard gagne près de p = 0,5, car sa borne ne tient pas compte de la variance.
- Une intersection des deux à α/2 chacun reste valide (union). Son gain n'est pas mesuré ici.
- Les autres points de R14 sont justes : cohortes définies avant observation, comparaisons multiples, simulation ≠
  démonstration, aucune acceptation sur une probabilité non calibrée.
- **Originalité : aucune.**

## 6. Tableau hypothèse / preuve / oracle / métrique / contre-exemple / statut

| # | Hypothèse | Preuve | Oracle | Métrique | Contre-exemple | Statut |
|---|---|---|---|---|---|---|
| R11a | Résultats indépendants, coûts additifs | Bellman, induction | Énumération de toutes les politiques | 0/400 (17 284 politiques) | — | Validé |
| R11b | Verdict certain quelles que soient les probabilités | Arrêt seulement si L ≥ τ ou H < τ | Monte-Carlo | 0 faux sur 120 000 | — | Validé |
| R11c | Gain notable sur l'ordre fixe | — | Meilleur ordre fixe | moyenne 0,47 %, max 15,8 % | 10/200 pire si mal calibré | Non démontré en général |
| R11d | Nécessité du DP exponentiel | — | Règle k-of-n polynomiale | 0/300 écart | — | **Réfuté** pour les poids unitaires |
| R11e | `impossible` définitif | — | API (F1) | `reject` → `unknown` | `e2e_f1.json` | Dépend de F1 |
| R12a | Hybride = complet | Recalcul sur entrées finales | Comparaison exhaustive | 0/288 | État partiel gardé | Validé si l'état partiel est jeté |
| R12b | Le local peut coûter plus d'évaluations | — | Comptage | local ≤ n toujours | — | Réfuté ; seules les constantes comptent |
| R13 | DSSE + Ed25519 sans nouvelle dépendance | Spécifications | Vecteur PAE, falsifications | 2/2 refusées | `reject` provisoire signé | Validé, avec la précaution F1 |
| R14 | Howard plus serré que l'actuel | Éq. (11) | Largeurs, Monte-Carlo | voir §5 | CP plus étroit pour p ≤ 5 % | Partiellement validé |

## 7. Références vérifiées (15/12/2026)

- arXiv 1303.0726 (SBFE), 2208.03810 (écarts d'adaptativité SBFE, 2022), 1003.3967 (Golovin & Krause, sous-modularité
  adaptative), 1109.3401 (Hellerstein, Özkan & Sellie : k-of-n et attributions Salloum–Breuer / Ben-Dov / Chang et al.),
  1810.08240 (Howard et al., v10 du 23/11/2026, éq. 2 et 11).
- DSSE (`dsse-lf/dsse`, protocol.md et envelope.md) ; RFC 8032 (EdDSA, janvier 2017) ; RFC 8785 (JCS).
- Les articles de 1981, 1984, 1990 et 1997 sont connus par leurs références bibliographiques. Leur texte n'a pas été lu.
