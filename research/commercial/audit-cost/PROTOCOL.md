# Audit — protocole apparié du 18 décembre

Question : quand le séquentiel AIS réduit-il le travail, face à une inspection classique bien réglée ? Hypothèse réfutable : le gain change de signe selon la fréquence des défauts et le prix d'une lecture.

N = 100 et 300, tolérance floor(N/10), alpha = 1/20. Populations synthétiques de 0, T-1, T, T+1 ou 2T défauts. Pour chaque cellule, 40 permutations uniformes partagées, graine 20261221. Mélange équilibré déclaré pour choisir le témoin avant observation des permutations. Oracle parfait, aucune obligation critique hors échantillon, aucun nouvel essai du certificat. Un seul regard statistique classique : choisir le couple taille/seuil minimisant le nombre attendu de lectures sur ce mélange par loi hypergéométrique exacte, puis inspection exhaustive si le regard échoue. Chaque bras peut conclure immédiatement si le résultat est déjà arithmétiquement déterminé. La sélection du couple utilise un coût de continuation jusqu'à N, approximation déclarée pour le choix du plan seulement.

Comparer au moteur AIS ppr_certifies avec prior par défaut. Mesurer lectures, fausses acceptations/rejets, temps d'évaluation local par paire (ordre aléatoire). Évaluer les coûts de lecture hypothétiques de 0, 0,1, 1 et 10 ms ; aucun prix monétaire imputé. Critère : gain positif de temps total modélisé et aucune dégradation de la garantie mathématique nominale. L'échantillon ne certifie pas le risque de population ; rendre tous les cas, même défavorables. Les deux bras ont accès aux mêmes étiquettes. Hors portée : cycle API, autorité d'observateur, stockage des certificats et temps humain.

## Complément analytique

Après observation des 400 paires, calculer les probabilités exactes des deux méthodes sur les dix populations déjà fixées. Propager des nombres entiers de préfixes pondérés par les complétions possibles. Conserver les mêmes plans. Vérifier la masse totale et le risque exact pour chaque cellule inacceptable. Évaluer le seuil de perte par fausse acceptation, exprimé en lectures équivalentes. À différence de risque nulle, aucun seuil fini ne compense les lectures supplémentaires. Les hypothèses portent sur des permutations uniformes et un oracle parfait.

Complément à risque réalisé apparié. Fixer pour le témoin un plafond égal au risque exact du PPR à T+1, déjà calculé. Choisir le plan par le même critère de conception. Calculer sa loi entière sur les dix cellules. La comparaison de qualité porte sur chaque cellule et sur le risque absolu à la frontière. Ne pas supposer que les deux courbes de risque coïncident ailleurs.
