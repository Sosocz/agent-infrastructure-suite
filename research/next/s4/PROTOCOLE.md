# Cycle S4 : protocole

Écrit le 23 décembre 2026, avant toute mesure S4. Vu avant rédaction : taille des jeux publics, réussite moyenne et coût médian par agent de Terminal-Bench. Graine 4042026.

## Règles communes (corrections de S3)

| Défaut S3 | Règle S4 |
|---|---|
| Réponses tronquées | Chaque réponse porte `cut`. Plus de 2 % de réponses coupées ou illisibles dans un bras : mesure nulle, recommencée avec une limite plus haute |
| Budgets différents | Comparaison à jetons égaux, entrée et sortie comptées. Sinon, coût par tâche juste |
| Bruit du serveur | Un bras témoin relancé à l'identique. Un écart plus petit que ce bruit n'est pas interprété |
| Un seul modèle | Trois familles : Qwen4 35B (3 bits, modifiée par un tiers), Granite 4.2 8B (IBM), Gemma 4 E4B (Google). Plus 49 modèles via résultats publics |
| Tâches inventées | Textes et essais réels et publics, code réel du dépôt. L'inventé est signalé |
| Multiplicité | Huit hypothèses principales ci-dessous, correction de Holm à 5 %. Tout le reste est exploratoire |
| Contamination | Codes de réponse opaques tirés au hasard, ou code privé jamais publié. Choix faits sur une moitié, jugés sur l'autre |

Trois états : **exploratoire** (vu avant d'être énoncé), **confirmé** (critère écrit avant, données neuves, Holm), **hypothèse** (non testé).
Trois origines : **publié par d'autres**, **reproduit**, **mesuré par AIS**.

## Hypothèses principales

### P1 et P2. Portefeuille d'agents (`portfolio`)
Données : Terminal-Bench 2.0, essais réels publics, 89 tâches, couples agent-modèle dont le coût est connu pour plus de 90 % des essais. Aucun calcul neuf.
Plan : suite d'au plus quatre essais, arrêt à la première réussite, supposée vérifiable. Glouton : à chaque rang, l'essai qui ajoute le plus de tâches résolues par unité de coût, sachant les échecs précédents (Streeter et Golovin 2008 ; Feige, Lovász et Tetali 2004). Appris sur la moitié des tâches, jugé sur l'autre, 200 partages.
- **P1.** À trois essais, coût ignoré, le plan conditionnel résout au moins 3 points de tâches de plus que trois essais du meilleur agent.
- **P2.** Après un échec, un agent d'une autre famille réussit plus souvent qu'un second essai du même agent, à réussite moyenne comparable (écart de moins de 5 points). Écart d'au moins 5 points.
Intervalles : bootstrap sur les tâches.

### L1. Localiser un souvenir périmé (`locate`)
Faits inventés, lecture et calcul par de vrais modèles. 24 faits en contexte, 2 périmés, chaque question en utilise plusieurs. Réponse vérifiée juste ou fausse, rien d'autre.
- **L1.** À erreur égale (au plus 5 % d'ensembles faux annoncés), `locate` utilise au moins 40 % de questions en moins que la vérification fait par fait, sur chacun des trois modèles.

### E1. Mémoire qui s'écrit elle-même (`equilibrium`)
Banking77, vrais messages de clients, codes opaques. L'agent range ses propres réponses en mémoire ; une part v seulement est vérifiée.
Courbe f(q) : justesse quand une part q de la mémoire est juste. Prévision : points fixes de q = v + (1 − v) f(q).
- **E1.** L'état final observé est à moins de 5 points de la prévision, pour chaque v testé, départ sain et départ corrompu.
Réfutation prévue comme plausible : les erreurs faites par l'agent se ressemblent, alors que f est mesurée avec des erreurs au hasard.

### C1. Chaîne complète
Banking77 et CLINC150, codes opaques, la moitié des codes change à mi-parcours. Quatre pièces : M (souvenirs les plus proches au lieu des derniers), V (seconde lecture), C (règle apprise, sans modèle, dans les cas où elle est certifiée), K (alarme de `sentinel` puis effacement). Seize combinaisons.
- **C1.** La chaîne complète coûte moins de jetons par tâche juste que la meilleure pièce seule, avec une justesse au moins égale. Test « meilleur que chacun » (Laska et Meisner 1989) : chaque comparaison doit réussir.
Interactions : effets factoriels du plan 2^4. Exploratoires.

### C2. Composition des moteurs d'évaluation
Les 109 couples agent-modèle réels arrivent un à un ; il faut garder le meilleur. Bras : essais fixes et seuil naïf, `referee` seul, `adaptive_gate` seul, les deux.
- **C2.** Les deux ensemble utilisent au moins 25 % d'essais en moins que `adaptive_gate` seul, sans plus de fausses promotions que 5 %.

### R1. Seconde lecture à budget égal
Tâches : prédire la valeur rendue par de vraies fonctions de ce dépôt, privé. Vérité obtenue par exécution.
- **R1.** Sur au moins deux modèles sur trois, la seconde lecture dépasse la majorité de réponses indépendantes au même nombre total de jetons. Des travaux publiés prédisent le contraire à petite échelle ([2607.28576](https://arxiv.org/abs/2607.28576)).

### T1. La valeur d'un souvenir dépend-elle du lecteur ?
Journal E1 de S3 rejoué sur Granite et Gemma.
- **T1.** Choisir les souvenirs avec les effets mesurés sur un autre modèle fait perdre au plus 3 points par rapport aux effets mesurés sur le modèle lui-même.

## Reproduction de résultats publiés
- `sentinel` contre les détecteurs de [River](https://github.com/online-ml/river) (BSD-3) : ADWIN, DDM, Page-Hinkley. Mêmes flux réels. Exploratoire.

## Ajouts datés

**23 décembre, 23 h 45, après lecture de E1 sans modèle de langue, avant toute mesure de E1 avec modèle.**
E1 est réfutée avec l'agent « vote des plus proches » : écart jusqu'à 48 points. Explication proposée, exploratoire : une réponse n'est juste que si sa lignée de copies remonte à une entrée vérifiée par des liens entre messages de même sens. Avec h la justesse quand toute la mémoire est juste, la part juste vaut alors q = v / (1 − (1 − v) h). C'est la vision duale du modèle du votant avec des agents obstinés (Mobilia 2003).
- **E2 (ajoutée aux hypothèses principales, neuf au total).** Avec un vrai modèle de langue, la justesse finale tombe entre h·q de la loi de lignée, moins 3 points, et la prévision à erreurs au hasard, plus 3 points, dans tous les cas testés : deux départs, parts vérifiées de 0, 5, 15 et 40 %, trois modèles. Mémoire 150, 600 tâches, justesse sur les 200 dernières, 12 codes.

**Chaîne complète, réglages fixés avant mesure.** 300 tâches, 12 codes, six codes permutés à la tâche 150. Le bon code est révélé une fois sur deux, au hasard, identique pour tous les bras ; seules les entrées vérifiées sont gardées (leçon de E1). M : 8 plus proches au lieu des 8 dernières. V : « vérifie ta réponse ». C : le vote des plus proches répond seul quand au moins 6 voix sur 8 concordent et que son taux d'erreur passé dans ce cas est certifié sous 20 % à 95 % par `frontier`. K : `sentinel`, perte moyenne tolérée 30 %, une fausse alarme pour 200 tâches vérifiées ; à l'alarme, seules les 8 dernières entrées restent. Bras complet lancé deux fois : bruit.

**L1, réglages.** Question : somme des prix d'un groupe de faits, calcul détaillé autorisé, 300 jetons. Taux d'erreur par groupe mesurés d'abord sur 60 questions séparées. Au plus trois faits périmés supposés, deux en vrai. 40 épisodes par modèle.

**23 décembre, 23 h 26. Corrections, avant lecture de toute mesure avec modèle (L1 en cours de collecte, résultats non lus).**
- L'heure « 23 h 45 » de l'ajout ci-dessus est fausse : il date de 23 h 20 environ. L'heure du commit Git fait foi.
- L1 : le programme lancé utilise 400 jetons et 120 questions de calibrage, et non 300 et 60 comme écrit plus haut. Ce sont les réglages du programme qui valent, pour les trois modèles.
- R1 : première collecte arrêtée au bout de quelques minutes et jetée sans être notée, car trop de réponses atteignaient la limite de 1 200 jetons. Vingt réponses brutes de contrôle ont été regardées, dont dix lues : toutes justes, sur les fonctions les plus courtes. Nouveau réglage : fonctions de 900 caractères au plus (code et appel), huit appels au plus par fonction, limite 2 000 jetons, quatre réponses indépendantes et une seconde lecture. Le budget de la majorité est celui de la seconde lecture, entrée comprise ; les réponses s'ajoutent tant que ce budget n'est pas dépassé, la première étant commune.
- C1 : l'enchaînement est le même pour les trois modèles. Test apparié par blocs de 25 tâches, puisque les tâches d'une même série dépendent les unes des autres.

**23 décembre, 23 h 31. Hypothèse ajoutée après une étude sans modèle de langue (`bench_memory_policy.py`), avant toute mesure avec modèle.**
- **M1 (dixième hypothèse principale).** Un agent qui marque ses souvenirs « vérifié » ou « copie », ne se sert des copies que faute de souvenir vérifié parmi les 8 plus proches et les oublie en premier réussit au moins 10 points de plus que celui qui stocke tout sans marque. Parts vérifiées de 5 et 15 %, trois modèles, 40 souvenirs vérifiés au départ, 150 places, 500 tâches, justesse sur les 250 dernières. Test par blocs de 25 tâches : écart supérieur à 10 points.
- La correction de Holm porte donc sur dix hypothèses.

**23 décembre, 23 h 33. Correction.** L’écart maximal de E1 sans modèle est de 65 points (CLINC150) ; le chiffre de 48 points cité plus haut ne vaut que pour Banking77.

**23 décembre, 23 h 34. Ajout à C1, après un essai à blanc avec un faux modèle, avant toute mesure.** L'essai montre que l'alarme sonne sans cesse quand l'agent n'a jamais tenu la promesse de 30 % de pertes : elle efface alors ce qu'il apprend. Les seize bras et le critère de C1 ne changent pas. Deux bras exploratoires s'ajoutent, MVCk et M-Ck : l'alarme ne s'arme qu'une fois la perte certifiée sous 30 % à 95 %.

**23 décembre, 23 h 35. Hypothèse ouverte `slowing_before_failure`, hors des dix principales, critère écrit avant mesure.** Agent sans modèle de langue qui stocke toutes ses réponses. 1 500 tâches avec 40 % de réponses vérifiées, puis cette part baisse jusqu'à 0 en 1 500 tâches. Signaux : variance et autocorrélation des moyennes par blocs de 25 tâches, sur 20 blocs, tendance retirée. Seuil de chaque signal réglé sur 40 séries stables pour 5 % de séries avec fausse alarme, jugé sur 40 autres stables et 40 en déclin. **Soutenue si** l'un des deux signaux sonne au moins 50 tâches (médiane) avant la simple moyenne glissante, réglée de même, sur les deux jeux. Réfutée sinon.

**24 décembre, 00 h 07. Après lecture de L1 sur Granite : L1 est réfutée.** Aucune conclusion en 80 questions, sur 40 épisodes. Granite se trompe dans 63 % des additions de quatre à huit prix, même avec des prix justes. `locate` 0.3 accepte des taux d'échec par taille de groupe. **L2, exploratoire, hors correction de Holm** : taux mesurés pour les tailles 1 à 5 (24 questions par case), 16 épisodes, 60 questions au plus. Les autres modèles passent quand même L1 avec les réglages d'origine.

**24 décembre, 00 h 32. Chaîne de Granite sur Banking77 annulée et refaite.** De 6 à 32 réponses sur 300 par bras coupées à 24 jetons, au-delà des 2 % admis dans chaque bras. Avant annulation : chaîne complète 69 % de réussite pour 609 jetons par tâche juste, souvenirs proches seuls 63 % pour 293. Collecte de CLINC150 arrêtée en cours. Nouvelle limite, 200 jetons, pour toute classification à venir, tous modèles. La mémoire qui s'écrit seule reste valable sur Granite : au plus 4 réponses coupées sur 600 par série. L'ancien fichier est conservé sous `data/annule-s4-chain-granite-banking77-24-jetons.json`.

**24 décembre, 00 h 42. Décisions après Granite, et demande de Soso (préqualification, traces publiques, activation conditionnelle).**
- L1, E2 et M1 exigeaient les trois modèles et échouent sur Granite : réfutées, plus aucune collecte pour elles. E1 l'était déjà. M1 : 0 point de gain à 15 % de vérification, −6,4 points à 5 %.
- L2 (exploratoire) : 16 séries justes sur 16, mais 41 à 43 questions contre 24 une par une. Aucun gain.
- Toute collecte passe désormais par `harness.py` : échantillon de qualification, arrêt dès qu'un bras est perdu à coup sûr, reprise exacte.
- **L3, exploratoire, critères écrits avant mesure.** Mesurer à part la lecture, l'addition et les deux ensemble (tailles 1 à 12, 40 questions par case). Puis chercher les souvenirs périmés avec le calcul confié au code. Succès si au moins 95 % de séries justes et au moins 25 % de questions en moins qu'une par une, sur Granite et sur Gemma. 30 séries par modèle.
- R1 : Qwen n'est mesuré que si Granite et Gemma se contredisent. C1 : CLINC150 sur Granite seulement, Banking77 sur Granite et Gemma ; C1 ne peut donc pas être confirmée sur trois modèles, seulement réfutée.

**24 décembre, 00 h 45. La préqualification arrête la chaîne sur Granite (Banking77) : consigne sans issue.**
L'échantillon de 40 tâches (246 748 jetons, 101 s) contient 10 % de réponses coupées à 200 jetons. Lecture des réponses coupées : aucun code montré ne convient, la consigne exige pourtant un code, le modèle argumente. Défaut de la question. Correction avant toute lecture de justesse : « or with the word none if no code fits », dans tous les bras et à la seconde lecture. « none » compte comme une réponse fausse, lisible. M1 et E2 gardent l'ancienne consigne : 9 réponses coupées sur 3 000, sous la limite de 2 %.

**24 décembre, 00 h 46. Quels souvenirs vérifier ? Hypothèses U1 et U2, écrites avant d'ouvrir MASSIVE.**
Exploration sur Banking77 et CLINC150 (`bench_upkeep.py`, `bench_revision.py`) : la politique adaptative construite ici (échantillonnage de Thompson par type de souvenir, réparation des descendants) perd partout contre une règle simple, ne garder que les réponses vérifiées. Le prototype est conservé dans `s4/upkeep_prototype.py`, il ne devient pas une brique.
Confirmation sur un troisième jeu jamais lu ici : MASSIVE, anglais (Amazon, données CC-BY-4.0, copie mteb), 16 tirages, famille de Holm séparée de deux hypothèses, test apparié unilatéral sur les tirages.
- **U1** : 10 % de réponses vérifiées, histoire calme. Ne garder que les réponses vérifiées gagne au moins 10 points sur tout garder.
- **U2** : 10 % de réponses vérifiées, moyenne des trois histoires. Vérifier d'abord les votes faibles gagne au moins 1 point sur vérifier au hasard.
Agent sans modèle de langage : une confirmation ici ne vaut que pour ce type d'agent.

**24 décembre, 00 h 51. L3 sur Granite, et correction de l'explication de L1.**
Lecture juste dans 97,5 à 100 % des cas, addition de nombres donnés juste dans 90 à 100 %, les deux ensemble 100 %, 100 %, 72,5 %, 30 % et 90 % (1, 2, 4, 8, 12 prix). Le modèle sait donc additionner : il annonce le total sans écrire les étapes. À 8 prix, 11 justes sur 11 avec étapes, 1 sur 29 sans. La consigne « briefly » de L1 y poussait. **L'explication donnée le 23 (« ne sait pas additionner ») est fausse.** L1 reste réfutée telle qu'elle était écrite : la question faisait partie de l'expérience.
Avec le calcul confié au code : 30 séries justes sur 30, 16,5 questions en moyenne au lieu de 24. Critères de L3 atteints sur Granite. Gemma suit.

**24 décembre, 00 h 52. Activation conditionnelle : hypothèse A1, écrite avant la fin de la chaîne refaite (l'échantillon de qualification seul est connu, sans lecture de justesse).**
- **A1** (hors des dix hypothèses de Holm, exploratoire). La chaîne conditionnelle M-Ck, sans seconde lecture, règle apprise seulement une fois certifiée, alarme armée seulement une fois la promesse certifiée, perd au plus 2 points sur la chaîne complète MVCK et coûte au moins 30 % de jetons en moins, sur chaque jeu et chaque modèle mesuré.
- Contributions : effet moyen de chaque pièce sur les huit paires qui ne diffèrent que par elle, puis interactions deux à deux, blocs de 25 tâches retirés 2 000 fois.
- Seconde lecture à la demande : mêmes souvenirs dans les bras M--- et MV--, donc réponses appariées question par question. Règle fixée ici : seconde lecture seulement si moins de six souvenirs proches sur huit portent le même code. Comparée à jamais et à toujours.

**24 décembre, 00 h 52. Note sur A1.** Pour vérifier le code d'analyse, il a tourné sur la chaîne annulée : la chaîne conditionnelle y perd 6 points. A1 n'est donc plus aveugle pour Banking77 sur Granite. Critère inchangé.

**24 décembre, 00 h 56. Arrêt anticipé de C1, décidé avant lecture.** C1 doit tenir sur chaque jeu et chaque modèle : un seul échec la réfute. Si Banking77 sur Granite la réfute, CLINC150 sur Granite n'est pas collecté. Gemma sur Banking77 reste mesuré, pour les contributions et A1.

**24 décembre, 01 h 01. Chaîne refaite sur Granite, Banking77 : 6 réponses inutilisables sur 5 700, collecte valable.**
- **C1 réfutée** : 669 jetons par tâche juste pour la chaîne complète, 316 pour les souvenirs proches seuls, avec 67 % et 61,3 % de réussite. CLINC150 sur Granite n'est pas collecté, règle d'arrêt ci-dessus.
- **A1 manquée** : la chaîne conditionnelle économise 57 % des jetons mais perd 5,7 points (de −0,3 à 12,7), pour 2 permis. Son alarme ne s'est jamais armée.
- La règle apprise n'a jamais été certifiée : zéro tâche sans modèle. Deux bras identiques donnent donc le bruit : même configuration, 67 % et 64,7 %. Un écart de 2 points ne se lit pas ici.

**24 décembre, 01 h 12. R1 change de tâches, avant toute lecture de justesse.**
Sur Granite, 36 réponses sur 82 atteignent 2 000 jetons avec les fonctions de ce dépôt : trop longues à dérouler. Collecte arrêtée à la main pendant l'échantillon. Nouvelles tâches, même nature : 200 fonctions de CRUXEval (Gu et coll. 2024, MIT), 900 caractères au plus, limite 1 500 jetons, une fonction par tâche. Hypothèse, budgets, notation et règle des 2 % inchangés. Jeu public depuis 2024 : il a pu servir à entraîner les modèles, ce qui touche les deux bras de la même façon.
`harness.py` arrête désormais un échantillon dès que ses réponses inutilisables seraient un accident sur mille : ici, après une dizaine de réponses au lieu de 82.

**24 décembre, 01 h 18. Gemma : L3 tenue, et un arrêt à tort.**
- **L3 tenue sur les deux modèles** (exploratoire) : 30 séries justes sur 30 chacun, 16,5 questions pour Granite et 14,7 pour Gemma, au lieu de 24. Gemma aussi saute les étapes : à 12 prix, 0 juste sur 37 quand il annonce un total, 3 sur 3 quand il écrit ses additions.
- La chaîne sur Gemma s'est arrêtée après deux réponses, à tort. Mémoire vide, le modèle répond un mot au lieu de « none ». Deux corrections : une réponse sans code montré n'est plus « illisible » (elle reste fausse), et l'arrêt pendant l'échantillon attend dix réponses. Aucun résultat de Granite ne change, sauf le décompte des réponses inutilisables, qui ne peut que baisser.

**24 décembre, 01 h 37. R1 : troisième et dernier jeu de tâches, justesse toujours pas lue.**
CRUXEval arrêté par la préqualification sur les deux modèles : 26 réponses coupées sur 64 pour Granite, 3 sur 80 pour Gemma. Ces modèles tournent en rond en déroulant du code. Dernier essai : 200 problèmes de GSM8K (Cobbe et coll. 2021, MIT), un nombre à trouver, limite 1 000 jetons. Hypothèse, budgets, notation et règle des 2 % inchangés. Ce n'est plus la même tâche qu'au départ : R1 porte désormais sur le calcul en mots. Si la préqualification échoue encore, R1 est déclarée non mesurable sur ces modèles.

**24 décembre, 01 h 38. Gemma, chaîne et transfert.** C1 réfutée aussi (746 jetons contre 317). A1 tenue sur Gemma, manquée sur Granite, donc manquée. Seconde lecture : −3,7 points, de −5,4 à −2,1. T1 : 1,7 point perdu avec les effets de Qwen, critère de 3 points atteint sur les deux modèles, non confirmé (p = 0,24, limite 0,006).

**24 décembre, 01 h 52. R1 close.** Granite arrêté dans l'échantillon, 5 réponses coupées sur 32 : non mesurable, comme annoncé. Gemma valable, 200 problèmes, aucune réponse inutilisable : seconde lecture 91,0 %, majorité 91,5 %, écart −0,5 point (de −3,0 à 1,5), 797 jetons contre 624. Il fallait un gain sur deux modèles : critère devenu inatteignable. Réserve : la première réponse est déjà juste à 90 %, peu de place pour un gain. `preflight` l'avait signalé sans arrêter.
**Fin des collectes de S4.**

**24 décembre, 02 h 39. Correction d'une note.** La page de la chaîne annonçait 20 sens : c'était 12, dont 6 codes échangés à mi-parcours. Aucun chiffre ne change.

## Correction datée du 24 décembre, 09 h 17 : P2

Trouvée par Codex3 en relisant `bench_portfolio.py`. Les deux côtés de P2 ne portaient pas sur les mêmes échecs, et le poids d'un échec dépendait du nombre de rivaux. Critère inchangé (au moins 5 points). Calcul refait dans `bench_second_chance.py` : +4,8 points (de 3,8 à 6,0). **P2 passe de confirmée à réfutée.** `bench_families.py` avait le second défaut : ses neuf paires sont recalculées, leur classement n'est plus cité.
