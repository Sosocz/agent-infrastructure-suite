# Contre-expertise indépendante Flow v2, Pulse et échange T79–T82

## Flow v2 sur PostgreSQL

`tests/independent/flow_v2_history.py` explore les linéarisations d'un historique. Chaque
appel possède son instant d'invocation et de réponse mesuré avec une horloge monotone. Le
chercheur élimine les ordres incompatibles avec la précédence réelle, rejoue les transitions
sur l'état séquentiel complet et exige les réponses et le dernier GET exacts. L'échec d'une
transaction ne modifie pas l'état de référence. Une limite de recherche rend un cas indécis
explicite. Deux historiques impossibles contrôlent que l'oracle peut effectivement rejeter.

Neuf historiques PostgreSQL locaux réussissent, trois ordres par taille, 8, 16 et 32 appels.
Une répétition sous charge a initialement atteint la limite de 100 000 visites sur 32
appels. Le chercheur élimine désormais les permutations de réponses sans changement
d'état déjà compatibles et dont tous les prédécesseurs sont exécutés. Déplacer une telle
réponse en tête du suffixe conserve l'état et toutes les contraintes de précédence.
Les neuf nouveaux historiques sont résolus en 5 à 15 visites chacun.
Le scénario de recette à 32 appels conserve les 16 opérations mixtes, ajoute
12 rejeux d'un effet déjà admis et quatre lectures ou mutations supplémentaires.
Trois exécutions du lot modifié passent (27 historiques, 5 à 12 visites par historique,
9,54 à 13,51 secondes par suite), avec plafond explicite de 5 000 visites. Le scénario
initial à 32 appels contenant davantage d'effets distincts reste une expérience de
stress dont certaines recherches ont été indécises.
Combinaison de spawn, effect, commit, cancel, revoke, suspend, preempt, resume et lectures.
Les suites observent la linéarisabilité de ces histoires, sans preuve universelle du stockage.
Le modèle séquentiel livré constitue la référence de sémantique; l'algorithme de recherche
et les captures sont indépendants. Les baux temporels ne sont pas inclus dans ces historiques.

La migration concurrente T78 est exercée par 16 appels simultanés (7 GET, 8 rejeux d'un
effet ancien, 1 spawn), avec 3 effets historiques, 5 flux finaux et 79 unités de budget
disponible. Tous les reçus de l'effet ancien restent identiques. Le test réussit avant
et après correction du stockage de l'ancre legacy. Le pilote ZIP sous rôle runtime appartient
à Codex1; le test de concurrence local utilise la base de test administrateur.

## Pulse anytime et dérive

Pour une cellule de probabilité conditionnelle constante p, chaque alternative q fixe a
un produit de rapports de vraisemblance de moyenne conditionnelle un. La somme à poids
1/K sur q > p (ou q < p) commence au plus à un. L'inégalité de Ville borne la probabilité
de franchissement à tout instant du seuil 2/alpha par alpha/2 de chaque côté. De part et
d'autre du taux empirique, la statistique est monotone en p, y compris les sauts lorsqu'un
point de grille entre ou sort. Les inconnus pris comme échecs au côté inférieur et succès
au côté supérieur donnent une enveloppe conservatrice de toute complétion vraie fixe.

L'inversion optimisée construit les log-sommes cumulées en O(K), puis recherche la coupure
de la grille en O(log K) par étape, contre O(K) précédemment. Cette phase approchée localise
les endpoints entiers en ppm. Un second calcul certifie chaque endpoint. Les points q
représentent exactement les constantes binary64 de la grille; q et 1-q sont convertis en
décimaux exacts. Les puissances entières sont calculées par multiplications dirigées. La
somme des vraisemblances alternatives est minorée avec ROUND_FLOOR. Le dénominateur
multiplé par 2K/alpha est majoré avec ROUND_CEILING. Rejet seulement si la borne basse
atteint la borne haute. Si la certification échoue, l'intervalle s'élargit d'un ppm, puis
jusqu'à la borne physique si nécessaire. L'enveloppe conserve donc l'erreur statistique
du modèle de grille pour les entrées représentées, indépendamment de la localisation
flottante. Le risque du routeur est un budget séparé du test fixe.

Pour le détecteur, sous E[X_t | passé] >= p0 et q < p0, chaque facteur est un e-facteur
conditionnel. Chaque terme suit R_t = (1 + R_{t-1}) LR_t. Leur somme normalisée M_t a
une augmentation conditionnelle moyenne au plus un. M_t + H - t est une supermartingale
non négative jusqu'à H, initialisée à H. Ville implique P(alarme avant H) <= alpha lorsque
le seuil est H/alpha. Une première détection flottante déclenche un recalcul dirigé de
la récurrence; aucune alarme n'est retournée sans borne inférieure certifiée. Les inconnus
sont traités comme succès, ce qui réduit tous les rapports pour q < p0.

Validation indépendante: comparaison des endpoints à Decimal65, calcul exact de la
masse des premiers franchissements sur horizon 32, quatre valeurs rationnelles p;
arbre exhaustif 256 trajectoires jusqu'à horizon 8 sous loi conditionnelle dépendante
respectant le plancher; cas extrêmes de risque et taille 1 000 000; injection d'une
inversion flottante erronée qui doit élargir l'intervalle. Les labels sont supposés
conformes à la vérité binaire fixe des unités et l'ordre est fixé. Une sélection
adaptative reste valide si la loi conditionnelle annoncée tient après sélection. La
garantie porte sur le flux effectivement compté. Le test de dérive est borné par H.

Le banc `research/program/pulse_grid_t82.py` conserve le comparateur T81 à balayage
complet. Résultats bruts dans `research/program/results/t82-pulse-grid.json`, timing pur
Python sur paires alternées, mêmes grilles et entrées. Le certificat est compris dans
la mesure de production. Les intervalles Clopper–Pearson de l'ancien test fixe restent
hors du nouveau certificat arithmétique.
1 244 comparaisons exactes au ppm, dont 216 cas mesurés en sept paires et 1 028 cas de
correction supplémentaires jusqu'à un million d'unités. Accélération médiane 2,02× avec
certification, 20,32× pour la seule localisation logarithmique.

## Sync et Flow: rejet de la correspondance littérale

`tests/independent/test_sync_flow_refinement.py` explore jusqu'à cinq opérations le produit
d'un modèle indépendant Sync à un bail et du noyau public Flow. 44 états concordants,
quatre contre-exemples minimaux:

- acquisition, renouvellement: Sync passe à époque 2; Flow renew reste à époque 1.
- acquisition, transfert d'une jambe de cycle: Sync ajoute 1; suspend puis resume ajoute 2.
- acquisition, libération, réacquisition: même nom Sync réutilisable; Flow commit ferme
  le flux définitivement.
- acquisition, expiration, réacquisition: tout membre admissible Sync peut réserver;
  Flow reclaim dépend des standbys préalablement désignés.

Le premier écart (ancien token de libération refusé par Sync, accepté après renew pour
commit Flow) est reproduit via les deux API sur PostgreSQL. Une génération Flow différente
par acquisition évite le problème du nom, mais la 512e acquisition successive est refusée
au plafond de 512 flux par arbre, même si les 511 enfants précédents sont fermés. Sync
continue. Une passerelle doit également résoudre les durées renouvelables, le nombre de
standbys (16 contre 256 membres de workspace), les changements de membres et les échéances
absolues. L'adaptateur de lecture ne promet donc pas d'équivalence opérationnelle.

## Échange et distribution

150 marchés stricts à 4, 5 ou 6 participants sont comparés à toutes les permutations de
toutes les coalitions. Aucune coalition ne peut améliorer faiblement tous ses membres
avec un gain strict pour au moins un. Cette propriété du cœur concerne le marché figé
complet sous préférences déclarées. Les votes volontaires, l'expiration et les retraits
changent le marché; ils ne garantissent pas que le plan complet soit exécuté. Six tests
API existants de consentement, rollback, fencing et reprise passent sur PostgreSQL.

Pour Flow distribué, le séquestre local conserve le budget maximal, mais un remboursement
différé change l'observation du budget disponible. La validation en deux phases garantit
une décision commune et récupérable sous les hypothèses du protocole. Les lectures qui
traversent les partitions demandent en plus une barrière de visibilité ou un instantané
global: des COMMIT PREPARED successifs peuvent exposer des versions différentes aux
lecteurs non coordonnés. Le niveau 3 reste une conception.

Références: Herlihy et Wing, *Linearizability* (1990),
https://www.cs.columbia.edu/~wing/publications/HerlihyWing90.pdf ; Howard et al.,
https://arxiv.org/abs/1810.08240 ; Shin, Ramdas et Rinaldo, https://arxiv.org/abs/2203.03532.
