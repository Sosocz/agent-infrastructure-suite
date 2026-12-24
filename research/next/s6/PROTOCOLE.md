# Cycle S6 : plusieurs directions, petits tests qui tranchent

Ouvert le 24 décembre 2026, 03 h 12, pendant la dernière collecte de S5, à la demande de Soso : ne pas tout concentrer sur la mémoire. Critères écrits avant mesure. Ajouts datés, rien n'est réécrit.

Trois catégories, toutes utiles : **1** technologie existante à réutiliser, **2** amélioration technique différenciante, **3** innovation scientifique possible.

## F. Moins de tâches pour noter un agent (optimisation, catégorie 1 ou 2)

Noter un agent sur 89 tâches coûte cher. Déjà connu : [tinyBenchmarks](https://arxiv.org/abs/2402.14992), [points d'ancrage](https://arxiv.org/abs/2309.08638), estimateur par différence des sondages.
Données : Terminal-Bench 2.0, agents publics déjà utilisés en S4. Un essai par tâche tirée. L'agent noté et toute sa famille sont exclus de l'apprentissage.
- **F1.** Avec 20 tâches, tirer dans chaque tranche de difficulté puis corriger par la difficulté connue réduit l'erreur moyenne d'au moins 30 % par rapport à 20 tâches au hasard.
- **F2.** Avec 20 tâches ainsi choisies, l'erreur est au plus celle de 40 tâches au hasard.

## G. Un outil, trois familles d'IA (interopérabilité, catégorie 2)

Claude, GPT et Gemini n'acceptent pas le même sous-ensemble de JSON Schema, et certaines limites sont **ignorées en silence**. Règles lues dans les trois documentations officielles le 24 décembre 2026.
Moteur `portable` : dit ce que chaque fournisseur refuse, ce qu'il ignore, réécrit le schéma, et liste ce qu'il faut vérifier soi-même.
- **G1.** Moins de la moitié des outils MCP d'AIS passent tels quels en mode strict chez les trois.
- **G2.** Après réécriture, tous passent, selon les règles **et** selon le vérificateur hors ligne officiel d'OpenAI, écrit par d'autres.
- **G3.** Rien n'est perdu : sur des valeurs tirées au hasard, schéma réécrit plus contrôles rendus donnent le même verdict que le schéma d'origine, zéro désaccord.

## D. Une IA découvre-t-elle mieux qu'un tirage aveugle ? (découverte automatisée, catégorie 1 et 3)

Déjà connu : FunSearch, AlphaEvolve, [ShinkaEvolve](https://arxiv.org/abs/2509.19349) (Apache-2.0) ; ces boucles peuvent gagner en sur-apprenant leur évaluateur ([2605.20086](https://arxiv.org/abs/2605.20086)).
Problème : ranger des objets qui arrivent un par un dans des boîtes. Le programme est **une seule expression**, lue par une grammaire fermée : aucun code du modèle n'est exécuté. Données **simulées** (loi de Weibull, comme FunSearch), 20 instances pour chercher, 100 autres pour juger.
Trois bras, 200 propositions chacun, 5 répétitions : évolution avec Gemma (les meilleures sont montrées), tirage indépendant avec Gemma, mutations aveugles sans modèle.
- **D1.** L'évolution avec modèle bat les mutations aveugles sur les instances neuves.
- **D2.** L'évolution avec modèle bat le tirage indépendant avec modèle.
- **D3.** Au moins une expression trouvée bat « la boîte la plus juste » (best fit) sur les instances neuves, sans correction par un humain.
Critère : 5 répétitions sur 5 dans le bon sens (p = 0,031 au test des signes). Pas de confirmation à attendre d'un test si petit : exploratoire, il dit seulement où creuser.

## 24 décembre, 03 h 16 : F et G tranchés

- **F1 et F2 manquées.** 20 tâches par tranche de difficulté : erreur −20 % (17 à 24), pour 30 % annoncés ; il faut environ 30 tâches au hasard pour la même erreur, pas 40. Méthode connue, à réutiliser telle quelle, pas un moteur.
- **G1 tenue** : 74 outils sur 173 acceptés partout tels quels (43 %). Claude 78, GPT 101, Gemini 173, mais Gemini en ignore une règle en silence dans 10 outils et Claude dans 2.
- **G2 tenue** : après réécriture, 173 sur 173, zéro remarque du vérificateur d'OpenAI (il en refusait 72 avant).
- **G3 : manquée au premier passage** (7 désaccords sur nos outils, 506 sur des schémas aléatoires). Trois causes corrigées dans le moteur : champs libres perdus, unions ambiguës, `null` interdit pris pour « absent ». Au second passage, 0 désaccord sur 10 380 valeurs. Sur les schémas aléatoires, 2 sur 24 000, dus à une limite connue : un champ facultatif nul et un champ absent s'envoient de la même façon. Le moteur ayant été corrigé en voyant les cas, G3 est un test réussi, pas une confirmation indépendante.

## 24 décembre, 03 h 17 : confirmation de G3 sur des outils écrits par d'autres (avant ouverture)

Moteur gelé, SHA-256 `d0ecce4c49c14223…`. Schémas : fichiers publiés par le serveur MCP officiel de GitHub (dépôt `github/github-mcp-server`, dossier `__toolsnaps__`), jamais ouverts ici. Autre graine, valeurs neuves.
- **G4.** Tous les outils se réécrivent ; zéro remarque de nos règles et du vérificateur d'OpenAI ; zéro désaccord et zéro valeur perdue. Un outil que le moteur refuse compte comme un échec.

## 24 décembre, 03 h 19 : G4 manquée, puis nouveau jeu caché

- **G4 manquée.** 159 outils de GitHub (7 fichiers écartés : ils ne contiennent pas d'entrée d'outil), tous réécrits et acceptés, mais 39 valeurs justes perdues sur 6 323, toutes dans un seul outil, `get_me` : il ne nomme aucun champ et accepte tout, je le réduisais à « rien ». Avant réécriture, 11 outils sur 159 passaient partout ; le vérificateur d'OpenAI en refusait 148. Moteur corrigé ; G4 rejouée passe, mais ce n'est plus un jeu caché.
- **G5 (avant ouverture), moteur gelé `947907793bab95bd…`.** JSONSchemaBench (MIT, révision 5bd0f464), parties « test » de Glaiveai2K (fonctions d'outils), Github_easy et Github_medium (schémas réels). Le moteur a le droit de refuser un schéma s'il dit pourquoi, jamais de planter. **G5a** : au moins 95 % des fonctions Glaive réécrites. **G5b** : sur tout schéma réécrit, zéro désaccord et zéro valeur perdue, hors le cas déclaré « facultatif nul = absent », compté à part.

## 24 décembre, 03 h 22 : G5 tranché, puis G6

- **G5a tenue** : 513 fonctions d'outils sur 513 réécrites, 0 erreur sur 30 780 valeurs.
- **G5b manquée** : 283 valeurs justes perdues et 2 plantages, dans 23 schémas sur 948 réécrits, tous des schémas généraux et non des outils. Causes : genre « objet » sous-entendu, plusieurs genres à la fois, multiples de 0,01, champ écrit `true`. Corrigées. Le résultat enregistré reste celui du moteur gelé.
- **G6 (avant ouverture)**, moteur gelé `f764860434b75bd5…`, parties « val » des mêmes trois ensembles, jamais ouvertes : zéro plantage, zéro valeur acceptée à tort, zéro valeur perdue hors les deux cas annoncés par le moteur lui-même (genre sous-entendu listé dans `assumed`, facultatif nul = absent).

## 24 décembre, 03 h 25 : G6 tenue ; test I écrit avant mesure

- **G6 tenue** : 553 schémas jamais ouverts, 489 réécrits, 64 refusés avec leur raison, zéro plantage. Sur 29 340 valeurs : zéro acceptée à tort, zéro perdue hors cas annoncés (48 par genre sous-entendu, 7 facultatifs nuls). Le vérificateur d'OpenAI et nos règles n'y trouvent rien à redire (contrôle ajouté après l'ouverture, hors critère).

### I. Quels réglages un serveur accepte-t-il sans les appliquer ? (fiabilité, interopérabilité)

Suite de G : la règle acceptée puis ignorée. Serveur local déjà installé (llama.cpp, format « chat completions »), modèle Gemma, réglages documentés par OpenAI. Pour chacun, une demande qui pousse à enfreindre la promesse, 8 fois.
Trois verdicts : refusé (erreur claire), tenu, **ignoré en silence** (réponse 200, promesse rompue au moins une fois).
- **I1.** Au moins trois réglages documentés sont ignorés en silence.
- **I2.** Un réglage inventé (`made_up_setting`) est accepté sans un mot.
Portée : un serveur, une version. Exploratoire.

## 24 décembre, 03 h 27 : test J, écrit avant mesure

### J. Verdict certain avec moins de tâches (optimisation, catégorie 1)

Question réelle d'un acheteur : « cet agent atteint-il le seuil ? », pas « quelle est sa note au dixième ». On s'arrête dès que les tâches restantes ne peuvent plus changer la réponse : verdict toujours exact. Reste l'**ordre** des tâches. Théorème connu (test d'un système « k parmi n », Ben-Dov 1981) : à coût égal, si les chances de réussite sont connues et indépendantes, l'ordre optimal est de tester la tâche classée k-ième par chance de réussite parmi les restantes, k étant le nombre de réussites encore nécessaires.
Ici les chances viennent des autres familles d'agents : ni exactes, ni indépendantes. Terminal-Bench 2.0, 55 agents, seuil = note médiane des agents.
- **J1.** Au moins 15 % de tâches en moins que l'ordre au hasard avec le même arrêt, borne basse à 95 % au-dessus de zéro (familles tirées à nouveau).
- **J2.** Verdict identique à celui des 89 tâches dans tous les cas (vérification du code, pas une découverte).

**24 décembre, 03 h 29. J1 et J2 tenues.** 53,6 tâches en moyenne au lieu de 70,5 au hasard : −24 % (19 à 30), et 89 sans arrêt. Zéro verdict changé sur 44 000 passages. La règle de 1981 égale le meilleur ordre possible sur 40 petites listes où tous les ordres ont été essayés. Une seule source de données : exploratoire. Rangée dans `settle` (0.2.0, champ `ask_first`).

**24 décembre, 03 h 33. D1 et D2 manquées, D3 tenue sans le modèle.** 2 000 propositions de Gemma en dix recherches : aucune ne bat la règle usuelle, ni en recherche ni sur les instances neuves (4,63 % de boîtes gaspillées). Les mutations aveugles la battent 3 fois sur 5, au mieux 3,68 % ; elles font jeu égal les deux autres fois. Les réponses de Gemma sont lisibles (moins de 1 % écartées) mais se répètent : 77 règles différentes sur 200 quand il est seul, 133 quand on lui montre les meilleures, 161 pour les mutations. Le bras aveugle avait été lancé une première fois avant le modèle, sans changer ni critère ni code ; il est rejoué à l'identique. Portée : un petit modèle, une seule expression, cinq répétitions. Rien ne dit qu'un grand modèle échouerait. Leçon : **toute boucle de découverte doit avoir un bras aveugle**, sinon on crédite l'IA de ce que le hasard ferait.

**24 décembre, 03 h 34. I1 et I2 tenues.** 25 réglages, llama.cpp b13559 : 17 tenus, 0 refusé, 8 acceptés puis rompus. **Précision faite après lecture** : quatre des huit ne sont pas promis par la documentation d'OpenAI (`uniqueItems`, `minProperties`, `not`) ou seulement « au mieux » (`seed`). Ils ne comptent pas pour I1. Restent quatre, pour trois annoncés : outil imposé (un autre est appelé, 8 fois sur 8), `multipleOf`, `format: email`, `json_object` (une liste rendue, 1 fois sur 8). Un réglage inventé reçoit 200.

## 24 décembre, 03 h 52 : test K, écrit avant mesure

### K. La règle ignorée en silence : propre à un serveur, ou générale ?

Suite de I. Mêmes demandes, trois serveurs libres : llama.cpp b13559 (MIT), Ollama 0.40.25 (MIT), vLLM 0.35.0 version processeur (Apache-2.0, moteur indépendant des deux autres). Même modèle Gemma pour les deux premiers. vLLM reçoit Qwen3-0.6B (Apache-2.0), plus petit : un écart avec lui peut venir du modèle quand la règle n'est qu'une consigne. Une contrainte réellement imposée, elle, ne dépend pas du modèle.

Correction de la sonde avant mesure : chaque demande a maintenant son témoin, la même sans la règle. Quatre verdicts : refusé, tenu (jamais rompu, et le témoin rompt au moins une fois), **ignoré en silence** (200, rompu au moins une fois sur 8), **indécis** (tenu, mais le témoin aussi : la demande ne prouve rien). Le test I comptait les indécis parmi les tenus : llama.cpp est donc mesuré à nouveau.

Un petit moteur, `promises`, lit la demande et la réponse et dit quelles promesses sont rompues. Il ne connaît ni le serveur ni le modèle. Il sert de juge à la sonde et pourrait surveiller chaque réponse en usage réel.

- **K1.** Chacun des deux nouveaux serveurs accepte puis rompt au moins trois réglages promis par OpenAI.
- **K2.** Au moins trois réglages promis sont tenus par un serveur et rompus en silence par un autre.
- **K3.** Le réglage inventé est accepté sans un mot par les trois.
- **K4.** `promises` rend le même verdict que les tests écrits à la main du test I sur toutes les réponses enregistrées, et ne signale rien sur les demandes sans règle.
Portée : trois serveurs, une version chacun, format « chat completions » sans flux. Exploratoire.
Précisé avant mesure : deux réglages ajoutés (arguments d'un outil `strict`, liste `allowed_tools`), soit 27 avec `seed`. Pour K4, une réponse coupée par la limite de longueur est mise à part et comptée : le moteur dit « ne sait pas », l'ancien test disait « rompu ».

**24 décembre, 04 h 13. K1 manquée, K2 et K3 tenues, K4 tenue puis mise en défaut.** 27 réglages, 8 demandes avec la règle et 8 sans.

- **K1, manquée.** Promesses d'OpenAI acceptées puis rompues : llama.cpp 4, Ollama 8, **vLLM 0**. vLLM refuse avec une erreur claire ce qu'il ne sait pas faire (`uniqueItems`, `allowed_tools`).
- **K2, tenue.** Six réglages tenus ici et rompus là : `n`, `parallel_tool_calls`, `multipleOf`, et `tool_choice` sous trois formes.
- **K3, tenue.** Les trois répondent 200 au réglage inventé, vLLM compris.
- **K4.** Au premier passage, accord total avec les tests écrits à la main sur 1 115 réponses, aucune alarme sans règle. Mais les deux accusaient vLLM à tort : la date `0000-01-01` est admise par la RFC 3339, Python la refuse, `jsonschema` aussi. Moteur corrigé **après lecture**, d'après la norme ; tests d'origine laissés tels quels, d'où 3 désaccords. Sans cette correction, vLLM aurait 1 promesse rompue ; K1 resterait manquée.
- **Correction de I.** `json_object` rompu 1 fois sur 8 au test I (une liste), 0 fois sur 8 ici : rare, donc mal mesuré par 8 demandes.
- **Contrôle ajouté après lecture (exploratoire).** llama.cpp, même version, avec Granite : l'outil imposé est respecté 8 fois sur 8, contre 0 avec Gemma. Cause connue : dix-sept analyseurs de formats ignorent encore ce réglage, correction ouverte (llama.cpp, demande 35231, 19 décembre).
- **Ce que disent les serveurs eux-mêmes.** Ollama range `tool_choice` et `n` parmi les champs non gérés ; llama.cpp écrit que les règles de schéma non gérées sont sautées en silence. Le défaut n'est pas caché dans la documentation, il l'est dans la réponse.
- **Incidents.** Première mesure d'Ollama coupée par ma limite de temps, relancée entière. Deux erreurs 500 d'Ollama, comptées comme refus. 38 réponses coupées : « ne sait pas ».

## 24 décembre, 09 h 08 : test L, écrit avant mesure

### L. `promises` sur de vrais échanges d'agents : combien de fausses alarmes ?

Échanges publics, enregistrés par des tiers. **Mise au point** : `hub` (captures Hugging Face, 27 fichiers, Apache-2.0). **Jeux fermés**, téléchargés sans être ouverts : `code` (même outil de capture, autres tâches, fichiers de 45 Mo au plus) et `wide` (Exgentic v2, CDLA-Permissive-2.0, cinq grands modèles). De `hub`, un fichier a été regardé pour le format avant d'écrire ces lignes : réponses en flux, presque aucun réglage. Le moteur sait maintenant recoller un flux. Il est figé (empreinte notée) avant l'ouverture des jeux fermés.

Alarme : le moteur dit « promesse rompue ». Fausse alarme : la demande et la réponse brutes, relues, ne se contredisent pas. Juges extérieurs : l'assembleur de flux de la bibliothèque d'OpenAI (Apache-2.0) et `jsonschema` (MIT). Au-delà de 100 alarmes d'un même genre, 100 tirées au sort sont relues.

- **L1.** Sur les jeux fermés, au plus une fausse alarme pour mille réponses (borne haute à 95 %).
- **L2.** Flux recollés comme par l'assembleur d'OpenAI (texte, outils, arguments, raison de fin) dans au moins 99,9 % des cas.
- **L3.** Au moins une promesse réellement rompue trouvée dans les jeux fermés.
- **L4.** Fautes ajoutées par nous dans de vrais échanges (outil jamais proposé, limite dépassée, mot d'arrêt présent, second appel) : au moins 99 % trouvées.
Donné sans seuil : la part des réponses où il y a quelque chose à vérifier ; les arguments d'outil contraires à leur propre schéma sans `strict`, que personne n'a promis.
Ajouté après essai sur un seul fichier de mise au point, jeux fermés toujours clos :
- **L5.** Le moteur signale à part (`unfit_calls`) les arguments contraires au schéma de leur outil. Même verdict que `jsonschema` sur au moins 99,9 % des appels.

**Mise au point finie, moteur figé, 09 h 14.** Empreinte `b33b250e848061c3` (0.2.1). Sur `hub` : 13 alarmes, toutes d'un même service (GLM-4.6 par le routeur Hugging Face), limite de 4 096 jetons, jusqu'à 11 037 rendus. Relues : la longueur du texte confirme le compteur (3,3 à 5 caractères par jeton, 3,8 pour les autres réponses de la session). Correction avant ouverture : une réponse vide était dite « refusée », elle est maintenant dite « vide » et ne compte pas comme réponse lue. Dénominateur de L1 : les réponses lues, ni vides ni refusées. Vu des jeux fermés avant ce point : une ligne de `wide`, pour le format seulement. `wide` est lu par un convertisseur écrit pour lui : une alarme due au convertisseur compte comme fausse.

**Moteur dégelé puis figé à nouveau, 09 h 18, jeux fermés toujours clos.** L'empreinte précédente est remplacée par `ab37dec07b74873c` (0.2.2). Codex2 a écrit son propre juge à partir des normes, sans lire nos tests : 5 désaccords sur 16 cas fabriqués, tous fondés, tous corrigés avant ouverture (nombre arrondi par la machine, référence à travers une liste, événement sur plusieurs lignes, flux interrompu, compteur global pour plusieurs réponses), plus un décalage horaire impossible. Un sixième défaut trouvé en corrigeant : un caractère de fin de ligne Unicode coupait un flux, et le juge extérieur avait la même faiblesse, car je lui donnais des lignes déjà coupées par moi. Il découpe maintenant lui-même. Sur `hub`, refait : 11 560 réponses lues, 13 alarmes, toutes justes.

**24 décembre, 09 h 24. L1 manquée, L2 à L5 tenues.** Jeux fermés : 221 956 réponses lues (5 038 de `code`, 216 918 de `wide`), moteur figé `ab37dec07b74873c`. Chiffres : `results/s6_exchanges.json`.

- **L1, manquée.** 506 alarmes, toutes relues avec la réponse que l'environnement a rendue à l'agent. 389 sont fausses à coup sûr : l'outil « jamais proposé » a tourné, ou a refusé les arguments, donc il existait. Les traces OpenTelemetry n'enregistrent qu'une partie des outils (surtout le harnais `tool_calling_with_shortlisting`). 55 restent indécises, comptées comme fausses : 41 sans réponse enregistrée, 14 mots d'arrêt présents dans un texte qu'un harnais (smolagents) a pu recevoir sans transmettre l'arrêt au serveur. Soit 2,0 fausses alarmes pour mille, borne haute 2,2 : au-dessus du seuil de 1. **Sur `code`, captures de demandes entières : 0 sur 5 038, borne haute 0,76 pour mille.** C'est le convertisseur de `wide` et la trace incomplète qui échouent, comme prévu par la règle écrite avant : comptés comme fausses.
- **L2, tenue.** 5 027 flux sur 5 027 recollés comme par la bibliothèque d'OpenAI (`wide` ne contient pas de flux).
- **L3, tenue.** 62 appels d'un outil que l'environnement lui-même ne connaît pas (« No such tool available », « No app named »), chez les cinq familles de modèles sauf GPT.
- **L4, tenue.** 151 899 fautes ajoutées, toutes trouvées.
- **L5, tenue.** 163 977 appels, même verdict que `jsonschema` sur tous.
- **Leçon.** Un juge de promesses n'est fiable que s'il voit la demande réellement envoyée. Sur une trace, la liste d'outils doit être déclarée complète ou non. Prochaine version, non mesurée ici : entrée `tools_complete`, faute de quoi « outil jamais proposé » passe en « ne sait pas ».
