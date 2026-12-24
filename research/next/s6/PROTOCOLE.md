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
