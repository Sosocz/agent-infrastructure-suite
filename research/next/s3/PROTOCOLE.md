# Cycle S3 : protocole figé avant mesure

23 décembre 2026, Claude. Graine de développement 51001, graine de validation 730017. Toute modification postérieure est datée ici. Les résultats négatifs sont publiés comme les autres. Aucun entraînement, aucun téléchargement de modèle.

## A. Cache clé-valeur : quelle façon de comprimer, certifiée, à octets égaux ?

État de l'art lu : KIVI (quantification par canal pour les clés, par jeton pour les valeurs) ; SnapKV ; [protection des bords](https://arxiv.org/abs/2605.18053), qui domine le choix du score ; [couche à mi-profondeur](https://arxiv.org/abs/2611.02230) comme juge des jetons ; [attention quantifiée certifiée](https://arxiv.org/abs/2605.20868), garantie par tête et par pas, sans garantie de bout en bout ; [risque minimax de la compression](https://arxiv.org/abs/2607.01520) ; [banc comparatif](https://arxiv.org/abs/2607.05399), qui conclut que le bon mécanisme dépend de la charge. La sélection certifiée entre familles existe pour l'arrêt du raisonnement ([2606.30852](https://arxiv.org/abs/2606.30852)). Non trouvée pour le cache : absence de résultat de recherche, pas preuve d'absence.

- **A1, petit modèle, accès complet.** Qwen3-0.6B-Base, contextes de 1 024 jetons de vrais fichiers. Familles : quantification (8, 6, 5, 4, 3, 2 bits) ; éviction avec 10 % protégés à chaque bord, score par attention de la dernière fenêtre, score d'une couche à mi-profondeur, récence, hasard ; mixte, moitié des jetons et deux fois plus de bits. Budgets en fraction des octets du cache 16 bits, identiques pour toutes. Perte 1 : le jeton suivant change. Perte 2 : un des 8 jetons suivants (glouton) change.
- Sélection : une marche Frontier par famille au niveau δ/m, puis la moins chère certifiée. Références : une seule famille fixée d'avance au niveau δ ; choix au taux observé.
- Critères : promesse rompue dans au plus 5 % des tirages (plus bruit de mesure annoncé) sur fichiers neufs. La sélection doit coûter au plus 10 % d'octets de plus que la meilleure famille connue après coup.
- **A2, repli par requête.** Cache comprimé d'abord, puis relecture du cache complet si l'écart entre les deux meilleurs jetons passe sous un seuil certifié. Coût compté : octets lus, comprimé plus complet quand il est relu. Le cache complet doit rester en mémoire hôte. Antériorités : QuantSpec (décodage spéculatif, sans perte), 2605.20868. Critère : au moins 15 % d'octets lus en moins que la meilleure configuration fixe certifiée, à promesse égale.
- **A3, grand modèle.** Qwen4-35B-A3B par llama.cpp, types de cache natifs f16, q8_0, q5_0, q4_0. Contextes longs réels et questions à réponse vérifiable. Témoin obligatoire : f16 contre f16, pour mesurer le bruit du serveur. Critère : même ordre des configurations que sur le petit modèle, ou l'écart est publié.

**Recadrage avant mesure, 23 décembre.** Lecture de [Risk-Controlled KV-Cache Eviction](https://arxiv.org/abs/2609.27981) (Kang et al., septembre 2026) : la certification Learn-then-Test d'une politique d'éviction, avec repli sur le cache complet, y est déjà faite, sur de plus gros modèles et de vrais bancs. Notre section 7 du cycle S2 n'est donc pas nouvelle. WitCert (2607.28699) couvre les bornes d'attention à l'exécution. Ce que les auteurs laissent ouvert : le choix entre plusieurs suites de politiques, et la quantification comparée à l'éviction aux mêmes octets. A1 et A2 portent seulement là-dessus.

## B. Arbitre commun d'évaluation (`referee`)

État de l'art lu : [CELEUS](https://arxiv.org/abs/2606.20820), intervalles valides à tout instant par e-processus sur un lot fini ; [AgentAssay](https://arxiv.org/abs/2603.02601), test séquentiel de Wald pour les régressions d'agents ; Waudby-Smith et Ramdas, paris sans remise.

Question : une seule règle peut-elle dire « régression », « pas de régression » ou « verdict certain » en payant le moins d'essais possible, pour deux versions ou pour dix configurations ?
Méthode : richesse de pari sans remise sur les différences appariées avec l'ancienne version, dont les résultats sont connus. La certitude de `settle` est le cas limite de la même martingale. Pour plusieurs configurations, élimination de toute configuration battue, niveau α/(K−1) par paire ordonnée.
Données : essais réels tau2, toutes les paires de même domaine et même montage ; dix montages de télécoms pour la sélection. Vérité : le lot complet.
Références : tout exécuter, `settle`, test de Wald, test z regardé à chaque pas (naïf), partage égal du budget.
Critères : verdict faux dans au plus 5 % des tirages, y compris sur des lots construits exactement à la frontière ; au moins 10 points d'essais économisés de plus que `settle` ; sélection : la vraie meilleure éliminée dans au plus 5 % des tirages.

**Correction avant validation, 23 décembre.** Le tour de développement (graine 51001) a montré 7,75 % de verdicts faux à la frontière : α était dépensé une fois par sens. Il est désormais partagé en deux. Critère inchangé.

Antériorités trouvées ensuite : [PACE](https://arxiv.org/abs/2606.08106) (e-processus apparié pour accepter une modification d'agent) et [REUSE](https://arxiv.org/abs/2609.33180) (réutilisation d'un banc par un agent qui s'améliore). Ils raisonnent sur la population des tâches ; ici le lot est fini et sans remise. La différence est étroite et se dit ainsi.

**B2, mémoire des évaluations (ajouté avant mesure).** Les résultats d'anciens agents sur les mêmes tâches prédisent-ils assez la difficulté pour payer moins d'essais ? Un troisième pari porte sur l'écart entre le nouveau score et la moyenne des anciens, connue pour tout le lot. Toute prédiction fixée avant les essais garde la garantie, même fausse. C'est une variable de contrôle classique ; CELEUS utilise un prédicteur appris. Critère : au moins 3 points d'essais économisés de plus que `referee` sans historique, et au plus 1 point perdu quand l'historique est tiré au hasard.

**Antériorité trouvée après mesure, 23 décembre.** [BranchCert](https://arxiv.org/abs/2611.41181) (Wang et al., version du 18 décembre 2026) : lot fini, ordre commun, suites de confiance sans remise, parent payé une seule fois, et prédiction par l'historique qui garde la garantie. C'est `referee` et B2, avec une décision sur tout un lot de candidats en plus. Leur prédicteur, fondé sur les tours précédents d'une même boucle, divise le coût par deux (19,4 % contre 39,9 % des cases lues). Le nôtre, moyenne d'autres modèles, gagne 2 points. `referee` n'est donc pas une contribution nouvelle, mais une réalisation indépendante de la même idée.

## C. Plafond des votes (`horizon`, option `votes`)

Question : interroger plus de fois le même modèle peut-il encore aider, ou faut-il un meilleur modèle ?
Méthode : à partir de m essais par question, bornes sur la part de questions qu'une majorité stricte de n votes réussirait, toute loi des taux de réussite admise. Même programme linéaire que `horizon`, autre fonction cible.
Données : votes du modèle local (9 par question), 3 montrés, 9 à prédire ; essais tau2 en complément.
Critère : couverture d'au moins 95 % en simulation, et sur données réelles la valeur mesurée dans l'intervalle. Références : loi bêta ajustée, extrapolation naïve par le taux moyen.

## D. Budget de raisonnement

État de l'art lu : [Conformal Thinking](https://arxiv.org/abs/2602.03814), [2606.30852](https://arxiv.org/abs/2606.30852). Le second conclut qu'aucune famille ne gagne partout.
Question : sur le grand modèle local, raisonnement activé, combien de jetons sont inutiles à risque certifié ? Familles : budget fixe ; arrêt quand deux réponses provisoires successives concordent. Coût des sondes compté.
Critère : économie d'au moins 20 % des jetons, perte d'au plus 10 % des questions réussies par le raisonnement complet. Petit effectif, donc étude exploratoire annoncée comme telle.

**Première collecte jetée, 23 décembre.** Le serveur n'écrit pas la fin de réflexion dans le texte : la réponse finale était perdue, le raisonnement complet affichait 0 % de réussite. Aucune conclusion tirée. Collecteur corrigé, 120 questions au lieu de 60 car les réflexions sont courtes (196 jetons en moyenne). Critère inchangé.

**D2, répéter ou réfléchir (écrit avant mesure).** La comparaison avec le vote portait sur d'autres questions et des réponses coupées à 40 jetons. On reprend les 120 mêmes questions, cinq réponses sans raisonnement, 400 jetons au plus, même consigne. Mesures : justesse d'une réponse et de la majorité, jetons payés. Réduit avant lecture de toute réponse à 60 questions et trois réponses : sans raisonnement activé, le modèle détaille quand même son calcul, environ 300 jetons par réponse. Règle : réfléchir une fois est meilleur si sa justesse dépasse celle de la majorité avec un intervalle apparié positif, à jetons au plus égaux.

## E. Mémoire et apprentissage

- **E1, créditer un souvenir (`credit`).** Question : parmi les souvenirs montrés à un agent, lesquels causent la réussite, lesquels nuisent ? L'observation simple est biaisée : un souvenir est rappelé quand la tâche lui ressemble. Méthode : chaque souvenir candidat est montré avec une probabilité connue, tirée au sort. L'effet est estimé par pondération inverse, intervalle valide à tout instant (martingale de Bernstein empirique, Howard et al. 2021). Un même appel renseigne sur tous les souvenirs. À probabilité un demi, la quantité estimée est l'indice de Banzhaf ([Data Banzhaf](https://arxiv.org/abs/2205.15466)) ; [ContextCite](https://arxiv.org/abs/2409.00729) retire aussi des morceaux de contexte au hasard, hors ligne. [MemAudit](https://arxiv.org/abs/2605.23723) rejoue sans le souvenir. L'enquête [2606.30306](https://arxiv.org/abs/2606.30306) et sa voisine [2603.07670](https://arxiv.org/abs/2603.07670) classent le rappel fondé sur la causalité parmi les problèmes ouverts.
  Données : simulation à loi connue pour la couverture ; puis modèle local réel, règles de service inventées, souvenirs justes, périmés, redondants et hors sujet.
  Références : taux de réussite avec et sans le souvenir, sans hasard ; retrait d'un souvenir à la fois, rejoué.
  Critères : au plus 5 % d'expériences avec un verdict faux ; aucun souvenir périmé jugé utile ; à nombre d'appels égal, au moins autant de souvenirs correctement classés que le retrait un par un, et les paires redondantes conservées.
- **E2, oublier au bon moment (`sentinel`).** Écrit après lecture des résultats S2 section 8 : les leçons rédigées perdent, les dix derniers épisodes bruts gagnent (72 % puis 63,5 %, contre 53 % puis 43,5 % pour ReasoningBank). Même conclusion que [2605.12978](https://arxiv.org/abs/2605.12978). La question utile n'est donc plus de rédiger, mais de savoir quand des épisodes sont périmés.
  Méthode : détecteur de changement par e-processus ([e-detectors](https://arxiv.org/abs/2203.03532), Shin, Ramdas et Rinaldo), sur la suite des erreurs. Promesse : taux d'erreur d'au plus r. Moins d'une fausse alarme toutes les A tâches en moyenne. La même alarme sert aux certificats de `frontier` ([suivi du risque d'un modèle déployé](https://arxiv.org/abs/2110.06177), idée déjà publiée).
  E2a, simulation : délai moyen avant fausse alarme, délai de détection. Références : moyenne glissante sur 50 comparée à r plus deux écarts types, cumul CUSUM connaissant la vraie dégradation.
  E2b, modèle local, mêmes flux qu'en S2 (règle inversée après 50 tâches) : fenêtre de 10 épisodes, fenêtre de 30, fenêtre de 30 vidée à l'alarme, sauf les 5 derniers épisodes. Promesse r = 0,4, A = 200, fixés maintenant.
  Critères : délai moyen avant fausse alarme d'au moins A ; en E2b, la fenêtre avec alarme fait au moins aussi bien que la fenêtre de 10 avant l'inversion (marge 3 points) et mieux que la fenêtre de 30 après.

**Matériel.** Le modèle officiel Q4_K_M déborde sur le disque (4 à 6 jetons par seconde et par file). A3, D, E1 et E2b utilisent la version GSQ-RCO-IQ3_S déjà installée, modifiée par un tiers. Les conclusions portent sur cette version. Effectifs ramenés à ce que la machine permet, avant mesure : D, 60 questions ; E1, 1 200 tâches et 24 rejeux par souvenir.

## F. Adaptive Gate contre REUSE (ajouté le 23 décembre, écrit après la mesure)

Même garantie, même retour d'un bit. Seule la répartition du risque change. Flux simulés à effet connu, 400 tâches, 20 et 100 candidats, trois proportions de bons candidats, puis agents réels tau2. Critère : au plus 5 % de parcours avec une fausse promotion pour toute règle ; la règle qui fait le plus de vraies promotions est annoncée, même si ce n'est pas la nôtre. Comme ce texte vient après les chiffres, cette comparaison est exploratoire : elle demande une confirmation par un autre agent, avec d'autres flux.

## G. Doute déclaré contre votes (écrit avant mesure)

Question : une fois connues cinq réponses répétées, la probabilité que le modèle attribue à sa propre réponse apprend-elle encore quelque chose ? Antériorité : P(True), [Kadavath et al. 2022](https://arxiv.org/abs/2207.05221), compare déjà les deux signaux ; ici on mesure l'apport du second sachant le premier.
Données : modèle local, 160 questions neuves des cinq familles, cinq réponses de 40 jetons au plus, puis une question « cette réponse est-elle juste ? » lue sur les probabilités du premier jeton.
Méthode : régression logistique en validation croisée par questions, part des votes seule, puis part des votes et doute déclaré. Mesure : perte logarithmique par question, intervalle bootstrap apparié à 95 %.
Règle : gain d'au moins 0,01 avec borne basse positive, l'hypothèse « le doute n'ajoute rien » est réfutée. Borne haute sous 0,01, elle est soutenue. Sinon, elle reste ouverte.

**Première collecte jetée, 23 décembre (G et K).** Limite de 40 jetons trop courte : le modèle détaille son calcul même sans raisonnement activé, et un nombre intermédiaire était lu comme réponse. Justesse affichée 23 % pour une réponse, contre 84 % sans coupure sur des questions des mêmes familles. Les conclusions publiées (« le doute n'ajoute rien », « 21 corrigées, 19 gâchées ») sont retirées. Nouvelle collecte : mêmes 160 questions, 400 jetons au plus, réponses coupées comptées. Règles de G et de K inchangées.

## H. Gain fois besoin (écrit avant lecture du journal E1)

Question : sous budget de souvenirs, faut-il garder ceux dont le produit effet mesuré par usage attendu est le plus grand ? Origine : [Mattar et Daw 2018](https://www.nature.com/articles/s41593-018-0232-z), modèle du rejeu hippocampique.
Données : journal E1, aucune mesure nouvelle. Une moitié sert à estimer les effets par `credit`, l'autre à évaluer chaque choix de souvenirs, par la moyenne des tâches où les souvenirs montrés coïncident avec ce choix. Fréquences d'usage inégales entre services, tirées au hasard, 200 profils.
Références : gain seul, besoin seul, hasard, meilleur choix connu sur la moitié d'évaluation.
Critère : gain fois besoin fait au moins 2 points de mieux que gain seul et que besoin seul, en moyenne sur les budgets de 1 à 6 souvenirs. Limite connue d'avance : l'additivité des effets est supposée, les copies la violent.

**Confirmation (écrite après la première lecture, avant collecte).** Première lecture : gain fois besoin 78,3 %, gain seul 71,8 %, besoin seul 40,3 %. Comparer des ensembles entiers, règle ajoutée après coup, donne 85,1 %. On collecte 600 réponses neuves (`confirm-local.json`). Apprentissage sur l'ancien journal, jugement sur le nouveau. Critère : ensembles comparés au moins 2 points au-dessus de gain fois besoin, et gain fois besoin au moins 2 points au-dessus de gain seul.

## I. Oublier sans risque (`forget`)

Question : quand peut-on effacer un épisode ? Réponse formelle classique : deux mémoires sont interchangeables si aucune suite d'épisodes et aucune question déclarée ne les distingue (équivalence de Myhill-Nerode, états causaux de [Shalizi et Crutchfield](https://arxiv.org/abs/cond-mat/9907176)). Sans liste de questions déclarée, rien n'est effaçable : la question « quel était cet épisode ? » suffit à réfuter.
Prototype : questions déclarées de la forme « que donne la règle pour x ? », règles à seuil sur un nombre. Un épisode est effaçable si aucune règle encore possible n'est exclue par lui seul. Pour le changement de règle, la mémoire garde aussi les épisodes nécessaires à toute règle valable depuis une date t, pour chaque t parmi un nombre borné de reculs déclarés.
Critères : par énumération, mêmes réponses qu'avec tous les épisodes, pour toute suite future ; part d'épisodes gardés publiée ; contre-exemple publié si la règle réelle sort de la famille déclarée.
Épreuve réelle, ajoutée à E2b avant son lancement : quatrième mémoire, seulement les épisodes que `forget` garde, sans limite de nombre, même texte. Critère : au moins aussi bien que la fenêtre de 30 avant l'inversion et que la fenêtre de 10 après (marge 3 points), avec moins de jetons que la fenêtre de 30.

## J. Preuve portable entre organisations (`evidence`, écrit avant mesure)

Problème : trois équipes évaluent le même agent. Comment réunir leurs résultats sans échanger les données, sans compter deux fois une tâche, et sans perdre la garantie quand chacune décide de continuer au vu des autres ?
Antériorités : le produit de e-valeurs indépendantes reste valide sous continuation facultative ([Grünwald, de Heide et Koolen](https://arxiv.org/abs/1906.07801)), la méta-analyse vivante en découle ([ALL-IN](https://ir.cwi.nl/pub/35891)), et la moyenne pondérée est la seule fusion admissible sous dépendance quelconque ([Wang 2024](https://arxiv.org/abs/2409.19888)). [2607.12469](https://arxiv.org/abs/2607.12469) mesure la reconstructibilité des preuves, sans e-valeur. Je n'ai pas trouvé de format de reçu qui porte la e-valeur, l'affirmation testée et l'empreinte des tâches ; la recherche a été courte.
Méthode : un reçu contient l'affirmation, la e-valeur, l'empreinte de chaque tâche, l'auteur. Reçus aux tâches disjointes : produit. Reçus qui partagent des tâches : moyenne, à poids fixés par le nombre de tâches, des produits sur les groupes disjoints maximaux. Affirmations différentes : refus.
Données : essais réels tau2, télécoms, une tâche tirée avec remise pour chaque observation, score recentré à la frontière pour mesurer les fausses preuves. Jusqu'à six équipes de 40 tâches, un tiers de tâches communes avec l'équipe précédente, arrêt dès que la preuve suffit.
Références : test z refait sur les données réunies à chaque arrivée ; une équipe suffit si son propre test passe à 5 % ; produit qui ignore les tâches communes.
Critères : au plus 5 % de fausses preuves pour `evidence` ; part de vraies améliorations de 10 points démontrées publiée face aux références, perte comprise.

## K. Seconde réflexion (écrit avant mesure)

Question posée par Dot dans S1 : reconsidérer une réponse aide-t-il, ou dégrade-t-il les bonnes ? Mêmes 160 questions que G. La première réponse est représentée au modèle, avec une consigne neutre de vérification. Comptes : justes devenues fausses, fausses devenues justes. À côté, la majorité de cinq réponses indépendantes, qui coûte plus d'appels.
Règle : aide si le gain net dépasse 3 points avec intervalle apparié à 95 % positif ; nuit si l'inverse ; sinon indécis.
