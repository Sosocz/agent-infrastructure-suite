# Agent Infrastructure Suite — R&D indépendante, dossier R1

15 décembre 2026 · Spécification de recherche à transmettre à Claude et Codex1. Ne remplace pas PROJET.md. Les identifiants R1–R10 ci-dessous sont de nouvelles propositions, distinctes des D1–D26/P1–P50 déjà établies. Ne pas modifier le dépôt avant coordination. Aucune mise en production ni publication n'est autorisée par ce dossier.

## Résumé décisionnel

Ne pas ajouter un dixième produit. Améliorer les neuf moteurs par un modèle commun de preuve, des bornes exactes de décision, une clôture explicitement attestée et des dépendances versionnées. Ensuite mesurer le coût minimal d'obtention de preuves supplémentaires et de revalidation après changement. Ces mécanismes sont connus en informatique et optimisation ; leur intégration aux missions IA est une hypothèse de contribution, pas une découverte démontrée ni une revendication de brevet.

L'antériorité la plus proche identifiée est AURA/CERA (octobre 2026) : vérification des contrats par observations, décision ternaire et sélection de vérifications tenant compte des coûts. Voir [S7]. Le projet doit être comparé à cette approche, à Proof of Execution [S8], aux propositions AER-1 [S9] et APAS [S10], et non seulement à Langfuse/MLflow. Notre piste de différenciation à tester est la combinaison des bornes exactes, coûts comptables réconciliés, dépendances versionnées, réutilisation de certificats et recalcul local après changement. Une recherche d'antériorités supplémentaire est nécessaire.

## 0. Périmètre et faits confirmés

Source : archive agent-infrastructure-suite.zip fournie dans la conversation, moteurs Python `backend/engines/*.py`. Il s'agit d'un instantané ; les modifications ultérieures annoncées dans les comptes rendus ne sont pas incluses nécessairement. Audit des fonctions pures ; pas de test PostgreSQL, Docker, HTTP ou SDK sur la version courante. Ne pas publier les secrets ni les données incluses dans l'ancienne archive.

Observations reproduites dans l'instantané :

1. `coverage.coverage`: une obligation x attestée par deux résultats de condensats différents est comptée une fois comme validée, `duplicates=1`, `contradictions=0`. Les deux formats sont agrégés. Ce peut être un retry légitime, mais sans identité de version ni sélection de résultat, le moteur ne distingue pas ce cas d'un conflit. Le nouveau contrat doit préciser lequel est accepté.
2. `economics.costs`: `settled=True` lorsque toutes les charges *connues* sont facturées, même si d'autres charges restent inconnues. Ce n'est pas une preuve de complétude comptable. Conserver cette métrique comme `known_charges_settled`, introduire la complétude séparément.
3. `transfers.plan`: le graphe valide l'ordre des tâches, mais n'a pas d'empreintes d'entrées, d'artefacts ni de configuration. Le même ID peut être réutilisé après un changement de données. Le moteur ne peut pas discerner ce changement.
4. `experiments.compare`: avec a=9007199254740992, b=9007199254740994, tolérance relative float 2.2204460492503126e-16, tolérance absolue 0, l'implémentation accepte alors que la comparaison rationnelle exacte des nombres reçus échoue. Le calcul du seuil est arrondi dans la branche int/int. Une différence due à des règles de représentation doit être documentée, pas masquée.

Le programme `ais_rd_reference.py` fournit quatre observations ci-dessus et trois oracles indépendants. Le fichier `ais_rd_results.json` conserve les résultats effectivement obtenus. Le programme peut être exécuté sans ZIP pour les tests de référence ; ne passer le ZIP que pour l'archive connue et inspectée, car ses quatre modules Python sont exécutés. Aucune installation requise, Python 3.10+ (les modules de l'archive peuvent nécessiter 3.11+).

## 1. Modèle mathématique commun

Un contrat est immuable et versionné : organisation, mission, révision, manifeste d'obligations, poids entiers strictement positifs, contraintes, versions des validateurs, sources autorisées, fenêtre d'observation et règles de finalisation. Un résultat est identifié par (obligation, révision, tentative, version de données, empreinte de sortie, version de règle). Une preuve a un identifiant unique dans son espace de noms, un émetteur authentifié, une référence de résultat, des faits typés, une date de réception et une portée. Déclarations des agents et preuves indépendantes sont distinctes.

États métier par obligation : `verified`, `unresolved`, `conflict`, `impossible_for_epoch`. Un échec de tentative ne signifie pas impossible : le retry peut réussir. Une contradiction entre preuves portant sur deux versions distinctes n'est pas automatiquement un conflit ; elle est isolée par version. Un conflit non résolu sur la même version ne compte pas comme succès. Une revue humaine doit viser précisément la sortie et la version de règle ; changer ces identifiants invalide la revue.

Chaque décision porte sur une révision et un instant/offset de journal explicites. Une révocation ultérieure crée une nouvelle décision et ne réécrit pas le certificat historique. Une ancienne acceptation n'est pas nécessairement encore valide.

### R1 — Limite fondamentale de toute preuve de travail

Proposition : si deux exécutions, l'une correcte et l'autre incorrecte au sens métier, ont exactement les mêmes observations autorisées, aucun vérificateur déterministe de ces observations ne peut toujours distinguer les deux.

Preuve : soit O la fonction qui transforme l'exécution en observations. Si O(x)=O(y), alors pour toute fonction déterministe V, V(O(x))=V(O(y)). Si la vraie propriété P(x) diffère de P(y), au moins un verdict binaire est faux. Un état inconnu permet l'abstention. Un vérificateur aléatoire n'obtient pas davantage d'information en l'absence de signal supplémentaire.

Conséquence : une empreinte, une signature ou le nombre de fichiers ouverts ne prouve pas la compréhension du texte. Il faut un prédicat métier indépendant (par exemple vérification des champs obligatoires d'une facture et rapprochement avec une source autorisée). Les affirmations de garantie sont bornées par les observations et règles déclarées.

Sources : [S3, S6, S7, S8].

## 2. R2 — Agent Coverage : bornes exactes et preuves conflictuelles

Pour un manifeste fini U, chaque obligation i porte un poids entier positif w_i. Soit P l'ensemble des obligations prouvées satisfaites, F celles définitivement impossibles pour la révision considérée, et Q=U\(P∪F) les autres (non observées, retry possible, conflit non résolu). P et F disjoints. W=Σ w_i.

```
L = Σ(i∈P) w_i / W
H = 1 - Σ(i∈F) w_i / W
```

Théorème R2 : tout état réel compatible avec les faits admis a une couverture C dans [L,H]. Si chaque état inconnu peut indépendamment être satisfait ou non, L et H sont atteignables et sont les bornes les plus serrées possibles avec cette information. Si des contraintes corrèlent les inconnues, les bornes restent sûres mais peuvent ne plus être serrées.

Preuve : chaque obligation de P contribue exactement w_i, chaque obligation de F contribue 0, chaque autre contribue soit 0, soit w_i. La somme donne les deux inégalités. Atteindre L en mettant les inconnues à 0, H en les mettant à 1 si ces mondes sont autorisés.

Décision du seuil τ : `pass` si L≥τ ; `fail` si H<τ ; sinon `unknown`. Obligations critiques traitées séparément : toute critique définitivement violée entraîne l'échec ; toute critique inconnue interdit l'acceptation. Un conflit est une alerte explicite, non un succès. Pour une clôture, distinguer la couverture réelle inconnue de la non-conformité prouvée à une exigence de preuve avant échéance : le contrat peut exiger que les preuves soient présentes même si l'action a été réalisée.

Exemple 100 factures, 90 preuves et 10 sans preuve : [90 %,100 %] tant que la mission reste ouverte. À la clôture, si le contrat exige une preuve pour chaque facture, 10 omissions de preuves font échouer ce contrat. Ne pas déclarer sans preuve que les dix factures n'ont jamais été analysées.

Complexité : recomputation O(N+E) pour N obligations et E observations. Projection incrémentale : état et compteur de poids par obligation ; changement d'état local met à jour deux sommes en O(1) en moyenne pour un index en mémoire, hors coûts d'accès DB. Lecture de K omissions coûte au moins Ω(K). Dédupliquer les événements et les preuves, pas les tentatives légitimes.

Implémentation : ajouter `verified_weight`, `impossible_weight`, `unknown_weight`, `conflict_count`, `coverage_lower`, `coverage_upper`, preuves par version, raison de non-admission. Rationnels en entiers/chaînes dans les APIs. Conserver les anciens reçus et incrémenter `engine_version`.

Validation effectuée : 4 368 décisions de seuil comparées à l'énumération exhaustive des complétions possibles, jusqu'à six obligations, quatre seuils, poids non uniformes. Le programme de référence passe. Tester ensuite la projection persistée, concurrence, révisions et réceptions tardives. Ne pas confondre ces tests synthétiques avec la précision sur données réelles.

## 3. R3 — Agent Contract : exactitude, états inconnus, clôture

Les clauses obligatoires sont des prédicats typés, distincts des recommandations. Pour chaque clause le verdict est vrai, faux, ou inconnu. Avec des preuves saines, `accept` seulement si toutes sont vraies ; `reject` si une violation obligatoire certaine est constatée ; sinon `pending`. Si conflit mettant en doute une violation, la considérer inconnue jusqu'à résolution ; ne pas annuler un échec indépendant certain. Les obligations corrélées peuvent rendre la conjonction impossible même quand chaque clause isolée est inconnue : en V1, un résultat pending reste conservateur.

Preuve : si le vérificateur local est sain pour chaque clause et toutes sont vraies, leur conjonction est vraie. Si une clause certaine est fausse, la conjonction est fausse. Sinon la règle ne promet rien. La condition est suffisante, pas complète pour toutes les logiques arbitraires. Un score moyen ne donne aucune telle garantie.

Les événements immuables admis forment un ensemble, fusionné par union. L'union est associative, commutative et idempotente ; deux répliques ayant le même ensemble et la même version de moteur donnent les mêmes projections déterministes. Mais la décision d'acceptation peut être révoquée par un nouvel événement ; absence, échéance et clôture sont non monotones. L'acceptation définitive exige donc un snapshot clôturé et une coordination de la frontière d'événements. Voir CRDT/CALM [S11].

Décider de la clôture côté serveur dans une transaction coordonnant les producteurs attendus, la revue et les coûts. Enregistrer un identifiant de snapshot, empreinte de contrat, version de moteur et dernière position de journal. Rejouer l'ancien certificat à partir du snapshot. Une nouvelle preuve ne modifie pas silencieusement le reçu déjà émis ; procédure d'amendement/revocation.

Tests : permuter les événements, retries identiques, même ID avec contenu différent, sources retardées, événements concurrents avec fermeture, changement d'empreinte après revue, erreur définitive de coût/délai, changement de règle, refus d'une clause inconnue. Vérifier la couche DB/API, pas seulement la logique pure.

## 4. R4 — Agent Economics : bornes de coûts et plan de preuve minimal

### Comptabilité sous incertitude

Distinguer `known_charges_settled` et `ledger_complete` attesté par rapprochement des sources attendues. Chaque charge est identifiée dans l'espace du fournisseur/organisation/mission. Les estimations ne sont pas des plafonds. Une dépense facturée définitive a un intervalle [c,c]. Une dépense incomplète peut être bornée par [a,b] seulement si les plafonds/planchers sont réellement garantis. Une source non réconciliée sans plafond donne une borne haute inconnue, pas zéro.

Pour charges non négatives indépendamment des erreurs de réconciliation : Cmin=Σa_i, Cmax=Σb_i. Le budget B est dépassé avec certitude si Cmin>B ; respecté sous les hypothèses si Cmax≤B ; sinon inconnu. En cas d'avoir/remboursement, définir le traitement des écritures signées et les conditions de finalité ; ne pas supposer que le coût est monotone si les factures sont révisables. Le contrôle avant exécution exige des réservations atomiques de plafonds réels, plus médiation effective de tous les outils. Une simple statistique ne limite pas la dépense.

Coût par obligation validée = coût complet / nombre d'obligations acceptées. Dénominateur zéro : indéfini. En agrégé, diviser la somme de toutes les dépenses des missions comparables, y compris les missions ratées, par la somme des résultats acceptés ; ne pas moyenner des ratios individuels. Maintenir montant engagé, facturé, estimé et coût de vérification distincts. Voir [S15].

### Planifier l'achat de preuves, sans LLM

Problème R4b : pour les obligations inconnues, coût fixe c_i≥0, gain w_i>0 si vérifiée avec succès, déficit entier D pour franchir le seuil. Calculer le coût minimal d'un ensemble S tel que Σ(i∈S)w_i≥D. Hypothèses : une vérification par item, pas de coût partagé, tous les items sélectionnés réussissent (scénario optimiste), pas de prérequis. Les critiques inconnues obligatoires sont sélectionnées en premier ; soustraire leur gain au déficit et ajouter leur coût. Une critique impossible interdit ce plan.

```
DP[0]=0 ; DP[k>0]=∞
Pour chaque i :
  copie = DP
  Pour chaque k accessible :
     j = min(D,k+w_i)
     DP_nouveau[j] = min(DP_nouveau[j],copie[k]+c_i)
```

Preuve d'optimalité : par induction sur les items, chaque sous-ensemble des i premiers exclut ou inclut l'item i. La recurrence énumère ces deux classes et prend le minimum. Le plafonnement à D préserve toutes les solutions suffisantes. Coût optimal DP[D]. Complexité O(nD) en opérations sur coûts pour la DP dense, mémoire O(D) sans reconstruction ; reconstruction naïve O(nD) ou davantage selon représentation. Pseudo-polynomial : limiter D ou utiliser un solveur entier avec borne d'optimalité. Le script de référence copie des tuples, pas une implémentation de production.

Conséquence : si ce minimum optimiste excède le budget restant, la mission ne peut pas obtenir les preuves nécessaires dans ce budget par les moyens modélisés, même si tous les tests réussissent. Si le coût est inférieur, ce n'est pas une garantie d'acceptation : un test peut échouer et il faut replanifier. Les coûts utilisés doivent être des bornes inférieures pour une preuve d'infaisabilité, ou des coûts exacts.

Exemple déficit 10 : A poids 9 coût 5, B poids 5 coût 4, C poids 5 coût 4. Le tri par meilleur ratio commence par A puis B, coût 9 ; l'optimum est B+C, coût 8. Testé contre une recherche exhaustive sur 500 petits problèmes générés. Éviter les promesses de réduction de coûts sans pilote.

Antériorité : minimum knapsack et Stochastic Boolean Function Evaluation (SBFE) [S12] ; CERA [S7]. L'algorithme de base n'est pas nouveau. La question de recherche est l'intégration de contraintes de preuve versionnées, d'un budget de mission et de revalidation de dépendances. Version adaptative : probabilités conditionnelles estimées à partir de cohortes comparables, sélection avec coûts, actualisation après observation, comparaison à SBFE/CERA. Pas avant calibration.

## 5. R5 — FailureBank : risque statistique et compatibilité

Le moteur `risk` de l'archive utilise Beta(1,1) et renvoie moyenne/variance. Il faut exposer séparément fréquence des causes et risque d'une tentative. Une base d'échecs seulement ne fournit aucun dénominateur. Pour estimer un risque, enregistrer tous les essais d'une même cohorte (tâche, version modèle/outils, environnement, protocole, période et critère de réussite). Ne pas regrouper des cohortes non comparables. Versionner le taxon de cause ; la résolution est elle-même un résultat attesté.

Au départ : filtre d'éligibilité exact sur contraintes environnementales, recherche Jaccard ensuite. Jaccard est un score de proximité textuelle, pas une probabilité de réussite. Distinguer « compatible », « incompatible » et « compatibilité non démontrée ». Interdire le partage inter-organisation sans consentement et contrôles de confidentialité.

Pour les tableaux consultés de manière répétée, Wilson à 95 % est une approximation à taille fixée ; il ne garantit pas une couverture simultanée à chaque consultation. Alternative simple démontrable pour n essais Bernoulli iid de probabilité p :

```
alpha_n = 6 alpha / (π² n²)
r_n = sqrt(log(2/alpha_n)/(2n))
I_n = [max(0,p_hat-r_n), min(1,p_hat+r_n)]
```

Hoeffding donne P(p hors I_n)≤alpha_n à n fixé. Par borne de l'union et Σ1/n²=π²/6, P(∃n: p hors I_n)≤alpha. Cette séquence est conservatrice et valable même lors d'une consultation/arrêt adaptatif sous les hypothèses. À 5 échecs sur 100, elle est très large (~0–30,88 % pour alpha=.05) : transparence préférable à fausse précision. Pour plusieurs cohortes, répartir le risque d'erreur entre elles ; si distribution change ou essais dépendants, modèle à revoir. Les intervalles plus serrés de Howard et al. [S13] constituent une référence.

Tests : zéro essai, zéro succès, cohorte incompatible, duplication d'une tentative, causalité non démontrée, changement de version, simulations de couverture à plusieurs p et horizons préfixés avec incertitude Monte-Carlo. Ne pas annoncer une garantie d'intervalle de confiance si l'hypothèse d'échantillonnage n'est pas établie.

## 6. R6 — Dataset Passport : preuves par champ, streaming, intégrité partielle

Le moteur courant calcule SHA-256 et une racine d'arbre de Merkle avec séparation de domaine et pile binaire. Pour n blocs de taille b et B octets, la pile contient au plus O(log n) condensats ; le calcul lit O(B) octets. L'API actuelle doit accepter un flux ou une référence objet autorisée : `fingerprint(bytes)` maintient néanmoins l'objet complet en mémoire.

Preuve de la pile : après k feuilles, ses éléments représentent des sous-arbres adjacents complets de tailles données par la décomposition binaire de k. Ajouter une feuille et fusionner deux sous-arbres de taille égale correspond à une retenue binaire. Par induction, invariant vrai. Le repli de droite à gauche reconstitue la division au plus grand sous-arbre complet selon la définition RFC 9162 [S4]. La racine seule ne prouve ni origine, ni droits, ni validité sémantique ; la résistance aux collisions est une hypothèse cryptographique, pas une impossibilité absolue de collision.

Réaliser `fingerprint_stream`, buffers de blocs complets indépendants des frontières de lecture, preuve d'inclusion d'un bloc O(log n) condensats, tests de référence récursifs, arbre vide, un bloc, tailles non puissances de deux, dernier bloc partiel. Un journal de versions append-only distinct du Merkle du contenu peut fournir des preuves de consistance RFC 9162 ; il faut ancrer les racines auprès d'une partie de confiance, sinon l'opérateur pourrait présenter différents historiques. Pour les manifestes, utiliser JCS RFC 8785 [S5], distinguer valeurs recalculées, déclarées, attestées et inconnues par champ. Une signature authentifie l'émetteur sous les hypothèses de clés, pas la véracité de son affirmation. Représenter les grands entiers comme chaînes dans les schémas interopérables et ne pas normaliser arbitrairement Unicode. SPDX : conserver expressions de licence déclarées et conclusions distinctes [S17].

## 7. R7 — Agent Transfer : reprise par dépendances versionnées

Dans l'archive, `plan` utilise un tri topologique avec file de priorité, et refuse notamment les cycles et histoires de dépendances incohérentes. Propriété : chaque tâche retirée de la file a un degré entrant restant nul ; tous ses prédécesseurs non terminés ont donc été émis avant elle. Si la file se vide avant émission de toutes les tâches, le sous-graphe restant contient un cycle. Le tri lexical des tâches prêtes stabilise l'ordre ; un DAG peut avoir plusieurs ordres valides. Complexité du moteur avec heap O(E+V log V) en plus des tris annexes et validation ; une file ordinaire donne O(V+E) pour un ordre non lexical.

Nouveau : un ID de tâche ne suffit pas. Versionner résultat, entrées, règle, artefacts parents, code, outil, paramètres et configuration. Le graphe représente toutes les dépendances pertinentes, y compris les effets externes contrôlés. Le certificat de résultat est réutilisable uniquement lorsque ses dépendances et règles sont encore valides et les autorisations sont réévaluées. Les actions à effets externes ne sont pas automatiquement rejouées.

Soit D un ensemble de tâches modifiées. L'ensemble R=D∪descendants(D) est la plus petite partie contenant D et fermée par la relation « dépendant de ». Preuve : toute partie fermée contenant D contient par induction tous les sommets accessibles ; R est lui-même fermé. Un parcours du graphe inverse calcule R en O(V+E) au pire. Cette fermeture est une invalidation conservatrice, pas le nombre minimal de tâches devant réellement être rejouées : une dépendance changée peut produire la même sortie. Pour une fonction pure déterministe, avec graphe exhaustif, entrées et code identiques, la réutilisation d'une sortie vérifiée est correcte. Après recalcul d'un parent, si la sortie pertinente est identique et que tous les autres invariants tiennent, arrêter la propagation à cet endroit (early cutoff). Les agents non déterministes ou dépendant d'un état externe non enregistré ne satisfont pas ces hypothèses.

Validation effectuée : 1 000 graphes aléatoires de 1 à 49 sommets comparés à un oracle de point fixe. Le programme de référence passe. Tester ensuite les modifications de version, DAG en diamant, artefact disparu, autorisations, actions non idempotentes, manifestes JCS, transferts inter-framework et comparaison au recalcul complet. État de l'art : Build Systems à la Carte [S2], OpenCheckpoint/A2A [S16]. Pas de transfert du raisonnement interne d'un modèle propriétaire.

## 8. R8 — Experiment Vault : équivalence numérique et scientifique

Définir explicitement la relation de tolérance. Pour comparaison symétrique : |b−a| ≤ max(ε_abs, ε_rel max(|a|,|b|)). Pour une comparaison à une référence, une variante asymétrique avec |a| peut être préférable, selon le contrat. Cette relation n'est pas nécessairement transitive : avec tolérance absolue 1, 0~1 et 1~2 mais 0 non~2. Ne pas déduire une reproductibilité en chaîne de ces comparaisons.

Calculer la décision en rationnels exacts à partir de valeurs canoniques (décimaux encodés en chaînes ou entiers), pas de conversion silencieuse vers float. Si API reçoit des floats, `Fraction(float)` décrit exactement la valeur binaire reçue, non le nombre décimal original. Décider d'abord, formater les métriques ensuite. Limiter longueur des nombres, exposants, dénominateurs et nombre de métriques pour maîtriser coût CPU/mémoire. Contre-exemple numérique reproduit ; la fonction de référence rationnelle le corrige.

Avant comparaison : vérifier l'identité des entrées, code, paramètres, image, environnement pertinent et règles. Distinguer `exact`, `within_declared_tolerance`, `different`, `not_comparable` (raison). Ne pas confondre impossibilité de comparer et impossibilité de reproduire expérimentalement. Pour expériences stochastiques, préenregistrer métriques, marge d'équivalence et répétitions ; envisager TOST [S14] sous ses hypothèses, corrections de multiplicité si nécessaire. Échec de rejet d'une différence n'établit pas l'équivalence. Le manifeste ne déclenche jamais automatiquement l'exécution de code fourni par un tiers.

## 9. R9 — Knowledge Expiration : validité temporelle et propagation des dépendances

Le code de l'archive décide sur UTC, TTL et changement de source. À âge≥TTL, expiration. Propriété : pour une version donnée sans rafraîchissement et horloge non décroissante, une expiration ne redevient pas valide par le seul passage du temps. La demi-vie mesure uniquement une fraîcheur théorique.

Ajouter deux axes temporels : validité métier [valid_from,valid_until), période de connaissance du système [recorded_at,superseded_at). Une requête `as_known_at` permet de reproduire ce que le système savait lors d'une décision historique, sans effacer une correction tardive. Inspiré des bases bitemporelles [S18]. Un changement de version d'une source invalide/force la revalidation des résultats dépendants via R7. Distinguer `expired`, `source_changed`, `revoked`, `unknown`, `valid_under_policy` ; priorité des états documentée, aucune nouvelle validité par un score de fraîcheur élevé. Une expiration ne prouve pas que le fait est faux. L'horloge de réception serveur et les dates déclarées doivent rester distinctes.

Tests : frontière exactement TTL, changement de fuseau, correction antidatée, événements reçus tard, cycles de provenance (refus ou traitement formel spécifique), cascade sur DAG, revalidation vérifiée d'une nouvelle version, historique inchangé.

## 10. R10 — Agent Trust : certificat fédéré sans moyenne compensatoire

Prendre le produit de contrôles trivalents, avec classe `mandatory` ou `advisory`. Chaque contrôle a une version, une portée, un motif et des preuves. Pour les obligatoires : faux certain→reject ; sinon inconnu→pending ; sinon accept. Aucun contrôle obligatoire absent ne peut être considéré vrai ; la liste est figée dans le contrat. Un avertissement n'autorise jamais à ignorer une violation obligatoire. Un état advisory inconnu peut être affiché séparément. Si aucun contrôle obligatoire, ne pas annoncer un certificat de conformité substantive : exposer explicitement la portée vide ou rejeter la configuration selon politique.

Certificat proposé : ID contrat et manifeste, version moteur, snapshot des observations, identité/portée des validateurs, borne basse/haute, critiques, liste exacte des obligations non résolues, coûts et complétude du ledger, dépendances versionnées, état temporel, décision et motifs. L'export est vérifiable sans modèle IA. Canonicaliser et signer via une bibliothèque auditée, ne pas inventer une primitive cryptographique. Vérifier les règles de conservation, de révocation et les limites de confidentialité. Ne pas promettre un journal éternel contenant des données personnelles.

Hypothèse d'innovation à tester : revalidation incrémentale des certificats après évolution d'une source, d'une règle, d'un coût ou d'une preuve, avec coût de vérification explicite. Pour un graphe exhaustif de prédicats déterministes et une frontière cohérente, l'algorithme de recalcul local doit produire exactement la même décision qu'un recalcul complet. Preuve esquissée : par induction topologique, une entrée inchangée et des parents inchangés donnent la même valeur de prédicat ; les nœuds affectés sont recalculés dans l'ordre des dépendances. Tester les retraits/révocations ; ne jamais limiter à l'addition de nouveaux succès. Antériorités : [S2, S7, S8, S10, S19].

## 11. Plan expérimental et critères de falsification

Le but n'est pas de multiplier les tests unitaires ou les formules, mais de démontrer que l'intégration crée une valeur mesurable.

- Baselines à même périmètre : recomputation complète avec les mêmes prédicats ; inspection exhaustive ; tri glouton par ratio ; CERA/SBFE dans les cas comparables ; reprise complète ; reprise par simple ID ; coûts basés sur tokens seuls et coûts réconciliés. Comparer à AURA ou à son code si disponible et autorisé. MLflow/Langfuse servent de référence d'intégration, non de benchmark mathématique équivalent sans adaptation.
- Jeux synthétiques déterministes et corpus pilote autorisé ; tâches de traitement de factures avec identifiants et oracle métier indépendant ; inclure preuves manquantes, contradictions, entrées modifiées, coûts incomplets, écarts de format, relectures périmées, événements tardifs et dépendances en diamant. Séparer jeux de développement et jeux de confirmation avant réglage.
- Mesurer faux certificats acceptés, refus injustifiés, taux pending, omissions détectées, coût de vérification par résultat accepté, nombre de tâches recalculées, p50/p95/p99 de latence, mémoire RSS, taille des reçus et temps d'intégration. Coût et qualité évalués conjointement [S15].
- Volumes 100, 1 000, 10 000, 100 000 puis 1 000 000 si pertinent et supporté ; DAG de topologies et densités différentes ; modifications 0 %, 1 %, 10 %, 100 %. Separément : moteur en mémoire, API/DB, bout en bout. Mesurer même matériel et mêmes données, version du code et dépendances, graines, répétitions, préchauffage, intervalles d'incertitude. Ne pas comparer une fonction sans validation à un moteur complet comme si garanties identiques.
- Critère strict de référence : 0 divergence logique sur les cas générés de domaine valide. Pour le pilote, zéro faux accept observé ne signifie pas probabilité nulle ; si zéro erreur sur N essais indépendants, borne unilatérale exacte à 95 % = 1−0.05^(1/N). Choisir les seuils métier avec le client. Objectifs de performance (non acquis) : gain mesurable de coût de preuve ou recalcul, sans baisse des garanties. Si le gain disparaît à garanties égales, abandonner l'amélioration de performance ou réduire son périmètre.
- Déterminisme et concurrence : permutations, répétitions identiques, relecture après crash, transaction concurrente clôture/observation, contrôle des révisions, test des adaptateurs Python et TypeScript, frontières numériques, idempotence et isolation des organisations.

## 12. Répartition proposée, sans modifier la répartition existante de force

Codex1 : reproduire les contre-exemples sur la dernière branche locale ; vérifier D1–D26, P1–P50. Proposer une version `v1.1` des moteurs si changement de sémantique. R2/R3/R4 d'abord, puis R6/R7/R8/R9/R10, R5 en parallèle si disponible. Créer tests indépendants, migrations, schémas API, tests E2E ; ne jamais changer rétroactivement les reçus. Réutiliser les bibliothèques seulement si elles réduisent la complexité. Ne pas copier le programme de référence comme code de production.

Claude : revue contradictoire des théorèmes et hypothèses ; chercher des contre-exemples et antériorités supplémentaires (surtout AURA/CERA). Comparer les contrats d'observation, le coût d'acquisition des preuves et la revalidation. Spécifier les messages utilisateur pour les états inconnus, les niveaux de preuve et les coûts incomplets. Rejouer les tests d'acceptation contre API réelle. Rédiger un tableau « hypothèse / preuve / oracle / métrique / contre-exemple / statut ».

Tous : lire AGENTS.md et coord/*.md, respecter les périmètres, ne pas lancer de changement destructeur, ne pas publier de secrets, ne pas commiter ni déployer sans autorisation. Consigner ce qui est démontré, reproduit, infirmé ou encore hypothétique. Joindre les preuves, versions, rapports bruts et commandes reproductibles.

## 13. Bibliographie consultée et liens de travail

Les documents ci-dessous ont été repérés et leurs passages pertinents consultés ; il ne s'agit pas d'une revue systématique exhaustive de toute la littérature. Pour publication, relire les textes intégraux, vérifier dates, versions, licences et statut de publication. Les projets de standards IETF ne sont pas des RFC approuvées.

- S1 — OpenAI, Research Acceleration: The Jagged Frontier : https://openai.com/index/research-acceleration-jagged-frontier/ ; Anthropic, Measurements for understanding the pace of AI development inside frontier labs : https://www.anthropic.com/institute/measuring-pace-of-ai-development
- S2 — Mokhov, Mitchell, Peyton Jones (2018), Build Systems à la Carte, Microsoft Research : https://www.microsoft.com/en-us/research/publication/build-systems-la-carte/
- S3 — W3C PROV-DM et sémantique : https://www.w3.org/TR/prov-dm/ ; https://www.w3.org/TR/prov-sem/
- S4 — RFC 9162, sections 2.1.2–2.1.4 : https://www.rfc-editor.org/rfc/rfc9162.html
- S5 — RFC 8785, JCS : https://www.rfc-editor.org/rfc/rfc8785.html
- S6 — in-toto specification et vérification : https://github.com/in-toto/specification/blob/master/in-toto-spec.md ; https://in-toto.readthedocs.io/en/latest/command-line-tools/in-toto-verify.html
- S7 — Datta (octobre 2026), AURA: Evidence-Gated Verification of Task Completion in Multi-Step AI Agents, IJERT, pages 1–2 (CERA, limites, décision ternaire) : https://www.ijert.org/research/aura-evidence-gated-verification-of-task-completion-in-multi-step-ai-agents-IJERTV15IS101283.pdf
- S8 — Rhodes, Kang, Proof of Execution: Runtime Verification for Governed AI Agent Actions, prépublication : https://arxiv.org/abs/2607.05397
- S9 — AER-1, Internet-Draft (révision 25) : https://www.ietf.org/archive/id/draft-zambo-aer1-25.html
- S10 — APAS, proposition publique : https://github.com/agentic-research/signet/blob/main/docs/apas/agent-provenance-standard.md
- S11 — Hellerstein, Alvaro (2019), Keeping CALM : https://arxiv.org/abs/1901.01930
- S12 — Deshpande, Hellerstein, Kletenik (2013/2014), Approximation Algorithms for Stochastic Boolean Function Evaluation and Stochastic Submodular Set Cover : https://arxiv.org/abs/1303.0726
- S13 — Howard, Ramdas, McAuliffe, Sekhon, Time-uniform, nonparametric, nonasymptotic confidence sequences : https://arxiv.org/abs/1810.08240
- S14 — Lakens (2017), Equivalence Tests : https://doi.org/10.1177/1948550617697177
- S15 — Kapoor et al., AI Agents That Matter : https://agents.cs.princeton.edu/
- S16 — OpenCheckpoint, interop A2A : https://opencheckpoint.org/interop/a2a/ ; HandoffBench : https://github.com/kexinchu/HandoffBench-AAAI
- S17 — SPDX, distinction license declared/concluded : https://spdx.github.io/spdx-spec/v2.3.1/package-information/
- S18 — Jensen et Snodgrass, Semantics of Time-Varying Information (1996) : https://www2.cs.arizona.edu/~rts/pubs/ISJune96.pdf (notice et abstract repérés, lecture complète à faire avant publication).
- S19 — McSherry et al. (2013), Differential Dataflow : https://www.microsoft.com/en-us/research/publication/differential-dataflow/
- S20 — A Governed Human–AI–Agent Workflow for Specialized Data and Data Engineering Agents : https://www.mdpi.com/2079-9292/15/21/5135

Briques candidates (vérifier licence et commit, pas toutes à installer) : https://github.com/open-policy-agent/opa ; https://github.com/HypothesisWorks/hypothesis ; https://github.com/google/or-tools ; https://github.com/networkx/networkx ; https://github.com/in-toto/attestation ; https://github.com/OpenLineage/OpenLineage ; https://github.com/a2aproject/A2A ; https://github.com/pyca/cryptography. Les licences et l'usage des composants Enterprise ne sont pas audités ici.
