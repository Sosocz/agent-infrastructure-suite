# R3 / R15 — audit séquentiel à risque limité : contre-expertise, moteur, intégration

Rédigé par claude, le 15/12 à 01:14 ; §0 réécrit à 01:22 après réception de l'archive R3. Pendant le relais de codex1. Aucune originalité scientifique n'est revendiquée : tout ce qui suit applique des résultats publiés (§5).

## 0. Dossier ChatGPT R3 : reproduction et contre-expertise

L'archive `E:\Downloads\AIS-R3-recherche.zip` a été déposée le 15/12 à 01:18. Elle contient 3 fichiers :

| Fichier | SHA-256 |
|---|---|
| `R3.md` | `40af5609…5fa3` |
| `reference.py` | `4db7de20…25fe` |
| `results.json` | `d7b347af…0a03` |

Protocole suivi :
- extraction dans un dossier vide du scratchpad ;
- lecture du code avant exécution : NumPy/SciPy et `fractions`, aucun accès réseau, seule écriture `results.json` à côté du script ;
- exécution depuis une **copie** avec `python -I` (Python système, NumPy 2.5.5, SciPy 1.18.0).

L'archive n'est pas copiée dans le dépôt : elle reste la source.

### 0.1 Reproduction

- `reference.py` régénère un `results.json` **identique** à celui livré.
- Les « 2 924 vérifications exactes » sont le risque exact de franchissement de la règle R15 sur Σ_{N=2..25} Σ_{K0=1..N} (N−K0+1) = 2 924 configurations (N, K0, K ≥ K0). Le pire risque est **1/120**.

### 0.2 Oracles indépendants

Script : `research/r3/verify_r3.py`, qui n'importe pas leur programme.

| Contrôle | Méthode indépendante | Résultat |
|---|---|---|
| 2 924 risques exacts | Ma chaîne de Markov exacte (`operating_characteristics`) et ma CDF hypergéométrique. Comparaison **cas par cas, fraction par fraction**, avec leur `finite_crossing` (`research/r3/compare_reference.py`) | **0 écart / 2 924**. Pire risque 1/120. Aucun cas > α. Risque non nul dans 385 cas seulement |
| Idem, sans chaîne de Markov | Énumération de toutes les dispositions des K défauts, N ≤ 10 | 0 écart / 219 |
| Bernoulli, α fixe relu à chaque pas, p = p0 = 5 % | Arithmétique entière exacte au lieu de la propagation flottante | h = 100 : 0,074821060243302 ; h = 1000 : 0,230672632701783. Accord à 10⁻¹³ |
| Bernoulli, α_t = α/(t(t+1)) | Idem | h = 100 : **exactement 0**, et non 4,33·10⁻¹⁵ (bruit flottant, que leur note signale d'ailleurs). h = 1000 : 1,847035·10⁻⁶, accord. h = 5000 non recalculé exactement |
| Tailles sans défaut, N = 10 000 | Ma CDF exacte | K0 = 10 → 2588 ; 100 → **294** ; 500 → 59. À chaque fois, n − 1 est insuffisant : confirmé |
| Clopper–Pearson 5/100 | Bissection sur la CDF binomiale exacte | Unilatéral 95 % : 10,2253 % ; bilatéral : 11,2835 %. Confirmé |

Sur le « 22,5 % rapporté par Claude » :
- c'est la borne de Clopper–Pearson **bilatérale au niveau α_n = 6α/(π²n²)**, soit 3,04·10⁻⁶ à n = 100 ;
- elle est **simultanée à tout instant** par union, comme indiqué dans `rapport-r1.md` (proposition C5) ;
- elle vaut 22,549 %. Le 10,2 % / 11,3 % de R3 est une garantie **à taille fixée**.

Les deux chiffres sont justes, mais pour des garanties différentes : ils ne se comparent pas. À garantie égale, il faut comparer des bornes simultanées.

### 0.3 Thèses de R3

| Thèse | Statut | Commentaire |
|---|---|---|
| Wilson descriptif ; CP couverture ≥ nominale à n fixé sous i.i.d. ; séquence de confiance simultanée | **Exact** | Cohérent avec R1 : Wilson relu en continu donne 38–49 % de non-couverture |
| α fixe relu à chaque pas : invalide | **Confirmé exactement** | Bernoulli : 7,5 % puis 23,1 %. Population finie : jusqu'à 17,9 % pour α = 5 % (§3.2) |
| α_t = α/(t(t+1)) avec un test exact par regard : risque ≤ α sous arrêt optionnel, pour tout K ≥ K0 | **Démontré et vérifié** | Σ α/(t(t+1)) = α (série télescopique). Le couplage par mêmes indices est même **trajectoriel** : la région de rejet est un ensemble inférieur en x, donc chaque trajectoire qui rejette sous K rejette aussi sous K0. Vérification exacte : 2 924 + 219 cas |
| La règle est « une référence de correction, non une optimisation » | **Confirmé et chiffré** | À garantie égale (risque ≤ α à tout instant), elle demande nettement plus de contrôles (§0.4). Au bord de la zone nulle, son risque réel est de 7,6·10⁻⁷ à N = 200, contre 3,6·10⁻⁴ pour PPR : extrêmement conservatrice |
| « Unknown → suspendre ou compter comme défaut » | **Valide, avec une précision** | Compter comme défaut est conservateur. Suspendre est valide si l'audit s'arrête. **Ignorer l'élément et en tirer un autre est invalide** : l'agent pourrait rendre « inconnus » les éléments défectueux. À interdire explicitement |
| Nouvelle révision = nouvel audit, budget de risque multi-audits explicite | **Exact** | Plusieurs audits au même α multiplient le risque global. Il faut une allocation explicite, par exemple Σ α_i ≤ α |
| Plans R11 et sélection ciblée ≠ tirage uniforme | **Exact, essentiel** | Un ordre choisi par le planificateur adaptatif détruit la garantie. Ordre d'audit = `audit_order` uniquement |

### 0.4 Comparaison à garantie égale

Risque ≤ α = 5 %, valide à tout instant, sauf la colonne « une taille fixe », valide à un seul regard. Contrôles nécessaires selon le nombre k de défauts trouvés :

| Population, seuil K0 | Une taille fixe (k = 0) | R3 α/(t(t+1)), k = 0 / 1 / 2 | PPR uniforme, k = 0 / 1 / 2 | PPR, prior fixé d'avance, k = 0 / 1 / 2 |
|---|---|---|---|---|
| N = 1000, K0 = 11 | 238 | 769 / 843 / 893 | 570 / 682 / 765 | 267 / 449 / 585, Beta(1,499) |
| N = 1000, K0 = 51 | 56 | 233 / 282 / 322 | 141 / 186 / 222 | 65 / 114 / 155, Beta(1,99) |
| N = 10 000, K0 = 101 | 291 | 1605 / 1892 / 2131 | 923 / 1174 / 1384 | 341 / 598 / 814, Beta(1,499) |
| N = 10 000, K0 = 501 | 59 | 273 / 337 / 391 | 156 / 207 / 251 | 69 / 121 / 166, Beta(1,99) |

Espérance du nombre de contrôles pour N = 1000 et K0 = 11, selon le nombre M de défauts réels :

| Méthode | M = 0 | M = 2 | M = 5 | M = 10 |
|---|---|---|---|---|
| R3 α/(t(t+1)) | 769 | 874 | 970 | 1000 |
| PPR uniforme | 570 | 699 | 880 | 1000 |
| PPR Beta(1,499) | 267 | 374 | 612 | 955 |
| Une taille fixe | 238 | 558 (escalade 42 %) | 805 (74 %) | 950 (93 %) |

Conclusion :
- la règle R3 est **correcte** ;
- à garantie identique, PPR uniforme la domine sur tous les cas mesurés ;
- PPR avec un prior fixé d'avance reste à +12 à +17 % de la meilleure taille fixe quand aucun défaut n'apparaît ;
- toutes deux sont disponibles dans `backend/engines/audit.py` : `spending_certifies` et `ppr_certifies`.

Données synthétiques : aucune généralisation.

## 1. Modèle et règles

Le module est `backend/engines/audit.py` (`EXPERIMENTAL = True`), en arithmétique rationnelle exacte. Le modèle est le suivant :
- N éléments, chacun avec une étiquette binaire **fixe** (défaut ou non), révélée par un contrôle exact de coût connu ;
- l'affirmation à confirmer est « au plus m0 défauts ». Pour Coverage, m0 = N − ⌈cible·N⌉ ;
- les éléments sont contrôlés dans un **ordre aléatoire engagé après le gel de l'affirmation**. Cet ordre vient de `audit_order` : tri par SHA-256(graine ‖ élément) ;
- la seule source d'aléa est cet ordre. Aucune indépendance entre étiquettes n'est supposée.

Le moteur ne mélange jamais deux types de garantie. Il renvoie l'un des quatre états suivants :

| État | Sens | Garantie |
|---|---|---|
| `refuted` | m0 + 1 défauts observés | Exacte : affirmation fausse |
| `proved` | Les éléments sains observés excluent à eux seuls m0 + 1 défauts | Exacte |
| `certified` | La séquence de confiance exclut tout compte > m0 | **Statistique** : P(certifier une affirmation fausse) ≤ α |
| `continue` | Il faut continuer. Budget épuisé : contrôle **exhaustif** du reste, puis verdict exact | — |

C'est le schéma d'un *risk-limiting audit* : l'audit confirme avec un risque ≤ α, ou il escalade vers le décompte complet (Stark 2008 ; Lindeman & Stark 2012). **Un audit statistique ne rejette jamais** : le rejet exige une preuve exacte.

**Règle séquentielle par défaut : le PPR.** C'est le rapport prior/postérieur de Waudby-Smith & Ramdas (NeurIPS 2020), pour un tirage sans remise avec prior bêta-binomial Beta(a, b) sur le nombre de défauts. J'en dérive la forme fermée exacte suivante :

R_t(m) = C(N,t)·C(t,k)·B(k+a, t−k+b) / B(a,b) / f(m), avec f(m) = C(m,k)·C(N−m, t−k).

Le compte m est exclu dès que R_t(m) ≥ 1/α (inégalité de Ville). Le prior ne modifie que la constante, donc la **puissance, jamais la validité**. Il doit être fixé avant l'audit. Comme f est log-concave en m, le maximum sur la région nulle s'obtient par bissection.

**Comparateurs implémentés :**
- `planned_certifies` : test hypergéométrique exact à des tailles pré-enregistrées, avec α/L par regard. C'est le schéma de Hu et al. 2026 ;
- `peeking_certifies` : test à taille fixe réappliqué à chaque contrôle. **Invalide, gardé pour la démonstration.**

## 2. Vérifications

Les tests sont dans `tests/test_r15_audit.py`. Le banc complet se lance avec `research/r3/bench_r15.py`, qui écrit `bench_r15.json`.

| Hypothèse | Oracle indépendant | Résultat |
|---|---|---|
| Forme fermée = rapport prior/postérieur | Bayes par force brute (prior × vraisemblance sur tous les m) | 0 écart. N ≤ 10 dans l'exploration, N ≤ 8 dans les tests, priors (1,1), (1,5), (1,7), (2,3), (3,2), tous (t, k, m) |
| Risque ≤ α pour toute affirmation fausse | Chaîne de Markov exacte de l'audit (rationnels), pour chaque M > m0 | 2 736 configurations (N ≤ 60, m0 ≤ 5, α ∈ {5 %, 10 %}, 3 priors) : risque max = **0,925·α** |
| Une affirmation fausse n'est jamais « proved » ; une vraie n'est jamais « refuted » | Même chaîne exacte | Vrai dans tous les cas |
| Validité sur populations réelles avec ordre SHA-256 engagé | Monte-Carlo, 400 audits, N = 300, M = m0 + 1 | 1 fausse certification sur 400 (0,25 %) pour α = 5 % |

À N = 200, au bord de la zone nulle (M = m0 + 1), le risque réel est minuscule : 0,0004 et 0,0019 pour α = 0,05. La règle est très conservatrice dans ces cas.

## 3. Résultats à garantie égale

Tous les chiffres de risque sont exacts.

### 3.1 Nombre de contrôles, coût et risque

Cadre : N = 1000, α = 5 %, coût = contrôles × prix unitaire. Le tableau donne l'espérance du nombre de contrôles, escalade comprise. La probabilité d'escalade est entre parenthèses.

**Tolérance de 1 % (m0 = 10)**

| Méthode | M = 0 | M = 2 | M = 5 | M = 10 |
|---|---|---|---|---|
| Exhaustif (exact) | 1000 | 1000 | 1000 | 1000 |
| Une taille fixe n = 238, acceptation si 0 défaut | **238** | 558 (42 %) | 805 (74 %) | 950 (93 %) |
| 7 regards planifiés, Bonferroni (Hu et al.) | 500 | 538 | 787 (30 %) | 993 (98 %) |
| PPR, prior uniforme | 570 | 699 | 880 | 1000 |
| PPR, Beta(1, 499) fixé d'avance | 267 | **374** | **612** | 955 |

**Tolérance de 5 % (m0 = 50)**

| Méthode | M = 0 | M = 12 | M = 25 | M = 50 |
|---|---|---|---|---|
| Une taille fixe (n = 56) | **56** | 529 (50 %) | 781 (77 %) | 951 (95 %) |
| 7 regards planifiés | 100 | 201 | 364 | 984 (97 %) |
| PPR, prior uniforme | 141 | 241 | 447 | 998 |
| PPR, Beta(1, 99) | 65 | **123** | **283** | 953 |

**Grandes populations**, contrôles nécessaires selon le nombre k de défauts trouvés :

| Population | Une taille fixe (k = 0) | PPR uniforme (k = 0 / 1 / 2) | PPR, prior fixé d'avance (k = 0 / 1 / 2) | Exhaustif |
|---|---|---|---|---|
| N = 10 000, tolérance 1 % | 291 | 923 / 1174 / 1384 | Beta(1,499) : 341 / 598 / 814 | 10 000 |
| N = 100 000, tolérance 1 % | 298 | 978 / 1253 / 1486 | Beta(1,499) : 350 / 618 / 844 | 100 000 |
| N = 10 000, tolérance 5 % | 59 | 156 / 207 / 251 | Beta(1,99) : 69 / 121 / 166 | 10 000 |

Lecture, sans généralisation :
- La taille d'échantillon dépend très peu de N. Le gain face à l'exhaustif est donc énorme pour une grande population dont l'affirmation est **largement** vraie.
- Ce gain disparaît quand l'affirmation est vraie de justesse (M = m0) : tous les plans approchent N.
- Le prix de la validité à tout instant est de +12 à +17 % face à la meilleure taille fixe quand aucun défaut n'apparaît, à condition que le prior soit adapté. Il atteint ×2,4 à ×3,3 avec un prior uniforme.
- Dès que quelques défauts apparaissent, la taille fixe escalade souvent. Le PPR est alors le moins coûteux.
- Le choix du prior est une décision de conception. Il doit être enregistré avant l'audit et ne jamais être ajusté sur les données.

### 3.2 Surveillance continue : la thèse de ChatGPT est confirmée exactement

On réapplique après chaque contrôle le test hypergéométrique exact à taille fixe, avec α = 5 %. M = m0 + 1, c'est-à-dire une affirmation fausse au plus près du seuil.

| Cas | Risque en surveillance continue | Même test utilisé une seule fois |
|---|---|---|
| N = 100, m0 = 2 | **9,99 %** | 4,81 % |
| N = 200, m0 = 2 | **11,45 %** | 4,94 % |
| N = 200, m0 = 5 | **16,54 %** | 4,90 % |
| N = 500, m0 = 5 | **17,94 %** | 4,95 % |
| N = 100, m0 = 0 | 5,00 % | 5,00 % |

Le cas m0 = 0 est sans inflation. C'est attendu : le premier défaut réfute, et la seule région de certification est monotone. Le résultat concorde avec mon constat R1, où Wilson à horizon fixe relu en continu donnait 38–49 % de non-couverture.

## 4. Proposition d'intégration

Rien de ceci n'est encore branché sur l'API (§6). Principe : **ne jamais confondre certification exhaustive et garantie statistique**.

1. **Coverage.** Population = éléments revendiqués, défaut = élément revendiqué sans preuve vérifiable au contrôle.
   - Nouvelle requête `POST /jobs/{id}/audit` (rôle manager). Elle gèle la liste revendiquée, tire une graine CSPRNG côté serveur, enregistre `SHA-256(graine)` et la graine dans le journal, puis expose l'ordre `audit_order`. L'agent ne connaît la graine qu'après le gel.
   - Les contrôles d'audit sont des événements `observer` ordinaires. Le rang dans l'ordre engagé est vérifié, et un contrôle hors ordre est refusé.
   - Le reçu Coverage garde ses bornes exactes `coverage_lower` / `coverage_upper`, **inchangées**. Il ajoute un bloc séparé `statistical_coverage: {state, risk_limit, checked, defects, prior, rule, seed_digest}`.
2. **Contract.**
   - Clause optionnelle `minimum_coverage_audit: {alpha, prior}`. Le contrat ajoute un contrôle **distinct** `coverage_statistical`, et `coverage` reste exhaustif.
   - Certificat R13 : nouveau champ `guarantee: "exact" | "statistical"`, plus `risk_limit`. Il faut un nouveau `schema_version` (`ais.mission-certificate/2`) pour garder la compatibilité des certificats v1.
   - La politique doit dire si `accept` peut reposer sur une garantie statistique. Le défaut est **non** : `pending`, puis escalade vers l'exhaustif.
   - Un audit ne produit jamais `reject` seul. `refuted` exige des défauts observés.
3. **Economics.**
   - `plan()` donne déjà : contrôles nécessaires selon les défauts trouvés, coût sans défaut, espérance de contrôles et de coût sous un taux de défauts supposé, probabilité d'escalade, coût exhaustif de référence.
   - Ajouts proposés : vérifier que l'escalade complète tient dans `maximum_cost_micros` avant de lancer l'audit, et facturer les contrôles comme charges `basis="billed"` ordinaires, ce qui laisse le rapprochement inchangé.
4. **Règles reprises de R3**, toutes compatibles avec ce qui précède :
   - le tirage est fait par le serveur, jamais par l'agent ;
   - index unique et transaction par résultat ;
   - un résultat `unknown` compte comme défaut, ou suspend l'audit, selon une politique enregistrée avant le tirage. Il n'est **jamais** remplacé par un autre tirage ;
   - toute nouvelle révision du manifeste ouvre un nouvel audit, avec un budget de risque multi-audits explicite ;
   - les audits ciblés (R11) restent séparés des audits aléatoires.
5. **Ce qu'une garantie statistique ne couvre pas :**
   - des étiquettes de référence fausses : le contrôle est supposé exact ;
   - une graine connue de l'agent avant le gel ;
   - des éléments ajoutés après le gel ;
   - un prior choisi après coup ;
   - l'arrêt sur une autre règle que celle enregistrée.

## 5. Références et statut de vérification

| Référence | Usage | Vérification |
|---|---|---|
| Waudby-Smith & Ramdas, *Confidence sequences for sampling without replacement*, NeurIPS 2020, arXiv 2006.04347 | Martingale prior/postérieur, CS hypergéométrique | Recherche en ligne (pages arXiv, NeurIPS, NSF). Théorème reconstruit et **vérifié numériquement** (§2) |
| Waudby-Smith, Stark & Ramdas, *RiLACS*, E-Vote-ID 2021, LNCS 12900, p. 124–139, arXiv 2107.11323 | Audit à risque limité par séquences de confiance | Recherche en ligne (métadonnées) |
| Howard, Ramdas, McAuliffe & Sekhon, Ann. Statist. 2021, arXiv 1810.08240 | Séquences de confiance uniformes ; comparaison R14 | Vérifié en R2 |
| Stark, *Conservative statistical post-election audits*, Ann. Appl. Stat. 2(2) 550–581, 2008, DOI 10.1214/08-AOAS161 | Définition du risque, escalade | Recherche en ligne (métadonnées) |
| Lindeman & Stark, *A Gentle Introduction to Risk-Limiting Audits*, IEEE S&P 10:42–49, 2012 | Vocabulaire | Recherche en ligne (métadonnées) |
| Waudby-Smith & Ramdas, *Estimating means of bounded random variables by betting*, arXiv 2010.09686 (v7, 2022), discuté à la RSS le 23/05/2023 | Martingales de pari, sans remise compris | Recherche en ligne (arXiv, document RSS). Volume JRSS-B non confirmé |
| SAS/STAT, PROC FREQ, limites exactes (Clopper–Pearson) | Définition de CP, conservatisme | Documentation SAS d'autres versions consultée. L'URL précise de R3 n'a pas été ouverte |
| Stark, ALPHA, arXiv 2201.02707 | Martingales de pari, comparaison future | URL vue en recherche seulement |
| **Hu, Zhou, Zhu & Liang, *Exact Finite-Population Sequential Auditing for Selective Release from Model-Proposed Candidate Sets*, Mathematics 14(18) 3427, 2026, DOI 10.3390/math14183427** | Article 2026 le plus proche de R15 | Page lue (début verbatim, suite résumée) |
| Zhou, Vossler, Sivaraman, Mai & Feng, *Adaptive auditing of AI systems with anytime-valid guarantees*, arXiv 2605.07002 (NeurIPS 2026 selon la page) | Audit adaptatif par pari | Résumé arXiv seulement |
| Panda, *GateAudit*, arXiv 2611.39541 (prépublication, 29/11/2026) | Audit à risque limité en rationnels exacts pour l'évaluation d'agents | Résumé seulement. Proche du produit : **antériorité à lire en entier** avant toute revendication |

Je ne sais pas lequel de ces articles « 2026 » visait ChatGPT, faute d'archive. Celui de Hu et al. correspond à la description : audit séquentiel exact sur des sorties de modèle.

Ce que j'en retiens :
- garantie = P(libérer et dépasser α) ≤ δ ;
- **regards planifiés** avec union bound : la garantie n'est **pas** uniforme dans le temps ;
- revue complète en repli ;
- 675 cellules génériques calculées exactement, risque de libération dangereuse maximal 3,998 % pour une limite de 5 % ;
- les auteurs qualifient eux-mêmes leurs économies de caractéristiques opératoires, et non d'économies observées.

Différence avec R15 : le PPR permet de s'arrêter à **n'importe quel** contrôle. Le prix de cette validité continue est chiffré au §3.1.

## 6. Reste à faire

1. ~~Reproduire R3~~ : fait (§0). Reste à recalculer exactement h = 5000 dans le cas Bernoulli, en espace logarithmique ou en rationnels.
2. Lire GateAudit et Hu et al. en entier. Comparer le PPR à une martingale de pari (ALPHA / Waudby-Smith & Ramdas 2024), qui peut être plus puissante.
3. Brancher l'API selon le §4, après décision produit sur l'acceptation statistique.
