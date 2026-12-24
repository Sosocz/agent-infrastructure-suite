# Carte des directions de recherche d'AIS

Écrite le 24 décembre 2026. Liste ouverte, aucun plafond. Trois catégories, toutes utiles :

- **1. Réutiliser** : une solution libre existe et suffit. AIS s'y branche.
- **2. Améliorer** : la technique existe, un manque précis reste. AIS apporte ce manque.
- **3. Inventer, peut-être** : question sans réponse trouvée. Rien n'est revendiqué avant preuve.

« Pas trouvé » veut dire : pas trouvé par une recherche courte. Licences lues dans les dépôts ce jour, code et poids à part. Résumés lus, pas toujours les textes entiers. Chaque ligne « prochain test » tient en moins d'une heure sur ce PC.

## 1. Cognition et raisonnement

- **1.** Planifier avec un solveur au lieu de laisser le modèle deviner : [OR-Tools](https://github.com/google/or-tools) (Apache-2.0, déjà dans AIS), [Unified Planning](https://github.com/aiplan4eu/unified-planning) (Apache-2.0), vérificateur de plans [VAL](https://github.com/KCL-Planning/VAL) (BSD-3). Les modèles de pointe rattrapent les planificateurs, sans garantie de validité ([2511.09378](https://arxiv.org/abs/2511.09378)).
- **2.** Déjà mesuré ici : un petit modèle qui lit bien et calcule bien séparément échoue aux deux ensemble ; laisser les sommes au code répare. À refaire sur de vraies tâches.
- **3.** Peut-on prédire, avant d'essayer, si une tâche doit aller au modèle ou au solveur ?
- **Prochain test** : 60 problèmes de planification, trois voies (modèle seul, modèle qui écrit le problème pour le solveur, choix par règle), plans jugés par VAL.

## 2. Apprentissage et auto-amélioration

- **1.** Améliorer des consignes par essais : [GEPA](https://github.com/gepa-ai/gepa) (MIT), [DSPy](https://github.com/stanfordnlp/dspy) (MIT). Adapter des poids : [PEFT](https://github.com/huggingface/peft), [TRL](https://github.com/huggingface/trl) (Apache-2.0).
- **2.** Les compétences écrites par un agent aident là où elles sont nées et souvent pas ailleurs ([SkillEvolBench](https://arxiv.org/abs/2605.24117), [GRASP](https://arxiv.org/abs/2605.29668)). AIS a déjà les moteurs qui refusent un faux gain (`adaptive_gate`, `skill_lifecycle`, `referee`). Manque : les brancher derrière GEPA.
- **Prochain test** : GEPA avec et sans `adaptive_gate` sur Banking77 ; combien de « progrès » survivent à des tâches neuves ?

## 3. Optimisation computationnelle

- **1.** Cache d'un serveur pour agents : bien résolu ([CacheWise](https://arxiv.org/abs/2606.16824), [CacheTTL](https://arxiv.org/abs/2511.02230), [SAGA](https://arxiv.org/abs/2605.00528)). Rien à refaire. Réglages : [Optuna](https://github.com/optuna/optuna) (MIT).
- **1, mesuré aujourd'hui.** Noter un agent avec 20 tâches tirées par tranche de difficulté : erreur −20 %. Objectif de −30 % manqué. Méthode de sondage ordinaire, à utiliser telle quelle.
- **1, mesuré aujourd'hui.** Savoir avec certitude si un agent atteint un seuil : 54 tâches au lieu de 89, et 71 au hasard, en choisissant la suivante par sa difficulté connue. Règle de [Ben-Dov, 1981](https://doi.org/10.1287/mnsc.27.12.1410), ajoutée à `settle`.
- **2.** Coûts inégaux entre tâches et chances mal connues : la règle n'est plus garantie optimale.
- **Prochain test** : même mesure avec le vrai prix de chaque tâche.

## 4. Mathématiques et nouveaux algorithmes

- **1.** Preuves : [Lean](https://github.com/leanprover/lean4) (Apache-2.0), [Z3](https://github.com/Z3Prover/z3) (MIT), [cvc5](https://github.com/cvc5/cvc5) (BSD modifiée). Formules à partir de données : [PySR](https://github.com/astroautomata/PySR) (Apache-2.0).
- **2.** Nos énoncés (`forget`, `locate`, `evidence`, `sentinel`) sont prouvés à la main et vérifiés par énumération, pas par une machine.
- **3.** Des modèles améliorent des bornes ouvertes ; l'[exposant du produit de matrices](https://www.alphaxiv.org/abs/2608.16884) est descendu à 2,371177 en août 2026, avec une recherche assistée. Hors de portée d'un seul PC. À notre portée : petits problèmes finis, vérifiables par énumération, venus des agents.
- **Prochain test** : réécrire en Lean l'énoncé le plus court (oubli sans effet) et voir s'il tient tel que nous l'avons écrit.

## 5. Intelligence collective

- **1.** Combien d'avis indépendants valent plusieurs modèles : bien couvert ([2610.35930](https://arxiv.org/abs/2610.35930), [Ringelmann](https://arxiv.org/abs/2606.02646), [2602.08003](https://arxiv.org/abs/2602.08003)). Reproduit ici, pas à réinventer.
- **2.** Choisir le prochain agent selon qui vient d'échouer (`portfolio`) : effet vu, à confirmer.
- **3.** Aucun des cinq protocoles d'échange actuels ne sait garder une voix dissidente ([2606.31498](https://arxiv.org/abs/2606.31498)). Que perd une équipe quand le désaccord disparaît du compte rendu ?
- **Prochain test** : sur des votes publics, résumé majoritaire contre résumé avec dissidence ; combien d'erreurs l'agent suivant rattrape-t-il ?

## 6. Connaissances et mémoire

- S2 à S5. Leçon de S5 : la date fait presque tout le travail, et c'est une méthode connue. **On n'y revient qu'avec une question neuve**, pas pour gagner un point.

## 7. Fiabilité et vérification

- **1.** Tests par propriétés : [Hypothesis](https://github.com/HypothesisWorks/hypothesis) (MPL-2.0, utilisable sans la modifier). Code prouvé : [Dafny](https://github.com/dafny-lang/dafny) (MIT). Actions à compenser : [RAC](https://arxiv.org/abs/2605.03409).
- **2.** Un code prouvé suit sa spécification, pas forcément la demande ([Verina](https://arxiv.org/abs/2505.23135), [2605.30914](https://arxiv.org/abs/2605.30914)). `intent_integrity` attaque ce manque pour les chiffres, pas encore pour le code.
- **3.** Combien de défauts une spécification faible laisse-t-elle passer, et peut-on l'estimer **sans** connaître la bonne ?
- **Prochain test** : prendre des fonctions publiques avec leurs tests, affaiblir la spécification exprès, voir si le nombre de programmes différents qu'elle accepte prédit les défauts.

## 8. Interopérabilité entre IA

- **1.** Décodage contraint local : [llguidance](https://github.com/guidance-ai/llguidance) (MIT), [XGrammar](https://github.com/mlc-ai/xgrammar), [Outlines](https://github.com/dottxt-ai/outlines) (Apache-2.0). Échanges : [MCP](https://github.com/modelcontextprotocol/modelcontextprotocol) (MIT vers Apache-2.0), [A2A](https://github.com/a2aproject/A2A) (Apache-2.0).
- **2, mesuré aujourd'hui.** Moteur `portable` : même outil pour Claude, GPT et Gemini. 74 outils d'AIS sur 173 passaient partout, et 11 sur 159 chez GitHub. Tous passent après réécriture. 489 schémas jamais vus, 29 340 valeurs, zéro erreur hors deux cas annoncés (55 valeurs).
- **Prochain test** : le brancher dans le serveur MCP d'AIS, derrière une option, sans toucher au pilote. Essai réel chez un fournisseur seulement si Soso l'autorise (payant).

## 9. Découverte scientifique automatisée

- **1.** Boucles d'évolution : [ShinkaEvolve](https://github.com/SakanaAI/ShinkaEvolve), [OpenEvolve](https://github.com/algorithmicsuperintelligence/openevolve), [FunSearch](https://github.com/google-deepmind/funsearch) (Apache-2.0).
- **2.** Les agents chercheurs annoncent beaucoup de fausses découvertes quand ils choisissent quoi publier ; vérifier à part sur des données gardées corrige ([résumé](https://aiweekly.co/alerts/audit-protocol-cuts-ai-science-agents-false-claims-to-13), source secondaire ; [2511.06701](https://arxiv.org/abs/2511.06701)). C'est la règle de ce laboratoire. Manque : la vendre comme un service, pas comme une discipline.
- **3, mesuré.** Un petit modèle n'apporte rien ici : 2 000 propositions, aucune amélioration, alors que des mutations aveugles battent la règle usuelle 3 fois sur 5. Non testé sur un grand modèle.
- **Prochain test** : prendre les règles publiées par une boucle d'évolution et chercher si le hasard, à nombre d'essais égal, les atteint.

## 10. Adaptation aux environnements

- **1 et 2.** Outils qui changent : bancs récents ([MCPEvol-Bench](https://arxiv.org/abs/2607.14642), [ProEvolve](https://arxiv.org/abs/2603.05910), [2610.23342](https://arxiv.org/abs/2610.23342)). Comparer deux versions d'un schéma : [jsonsubschema](https://github.com/IBM/jsonsubschema) (Apache-2.0).
- **3.** Un agent qui garde en mémoire l'ancienne forme d'un outil : cas signalé comme non testé ([2607.21635](https://arxiv.org/abs/2607.21635)).
- **Prochain test** : deux versions publiées des outils de GitHub, mémoire de l'ancienne, local seulement ; le modèle suit-il le souvenir ou le schéma ?

## 11. Architectures neuronales

- **1.** Modèles hybrides libres : [Granite 4](https://github.com/ibm-granite/granite-4.0-language-models), [Mamba](https://github.com/state-spaces/mamba) (Apache-2.0). Mémoire apprise à l'usage : [titans-pytorch](https://github.com/lucidrains/titans-pytorch) (MIT). Le code de [TTT-E2E](https://arxiv.org/abs/2512.23675) n'a pas de licence reconnue : à lire, pas à reprendre.
- **2.** Une mémoire hybride ne se coupe pas comme un cache ordinaire. Quand on retire un souvenir du texte, que reste-t-il dans l'état du modèle ?
- **Prochain test** : petit modèle hybride local ; supprimer un fait du contexte sans recalculer, puis demander le fait. Compte aussi pour l'effacement des données.

## 12. Protocoles et standards

- **1.** Traces : [OpenTelemetry](https://github.com/open-telemetry/semantic-conventions) (Apache-2.0). Attestations : [in-toto](https://github.com/in-toto/attestation) (licence à relire avant usage).
- **2.** Une panne muette se voit ailleurs que dans les schémas : une limite que le fournisseur accepte sans l'appliquer. Un petit format « ce que j'applique, ce que j'ignore », publié par chaque serveur, n'a pas été trouvé.
- **Prochain test** : écrire ce format en une page, le remplir pour les trois fournisseurs avec `portable`, voir s'il suffit à décider sans leur documentation.

## Problèmes auxquels nous n'avions pas pensé

1. **La règle acceptée puis ignorée.** Vu dans les schémas, puis mesuré sur le serveur local : 8 réglages sur 25 acceptés puis rompus, dont 4 promis par le format. Le pire : on impose un outil, un autre est appelé. **Fait (test K)** : trois serveurs, promesses rompues llama.cpp 4, Ollama 8, vLLM 0 ; les trous diffèrent aussi selon le modèle. Moteur `promises`. **Fait (test L)** : sur 221 956 réponses réelles, aucune fausse alarme quand la demande est complète, 2 pour mille sur des traces partielles (L1 manquée). **Test suivant** : entrée `tools_complete`, puis le brancher sur des échanges réels d'agents et compter les fausses alarmes ; ajouter le format « messages » de Claude et le flux.
2. **Le modèle change sous le même nom.** Déjà étudié ([2512.03816](https://arxiv.org/abs/2512.03816), [2603.19022](https://arxiv.org/abs/2603.19022)) : catégorie 1. Reste, catégorie 2 : quels certificats AIS tombent alors ? `sentinel` sait répondre si on lui donne le signal.
3. **La mesure cassée qui a l'air bonne.** Nous l'avons vécu deux fois (réponses coupées). Étudié depuis ([2608.02786](https://arxiv.org/abs/2608.02786)). `preflight` en couvre une partie.
4. **Savoir quand demander.** Bien mesuré ([2604.09408](https://arxiv.org/abs/2604.09408), [2605.07937](https://arxiv.org/abs/2605.07937)). Reste à lire en détail : comment ces bancs comptent le temps de la personne interrompue.
5. **L'effacement réel.** Une donnée effacée de la mémoire survit dans les règles apprises, les résumés, les caches. `forget` ne traite que les épisodes. **Test** : effacer un client, chercher ce qui permet encore de le deviner.
6. **La part du hasard dans une découverte.** Un tirage aveugle fait-il aussi bien ? Ici, il a fait mieux (test D). Tout service AIS de découverte doit fournir ce bras témoin.

## Ordre proposé

Par information gagnée sur temps dépensé, tous sans dépense : spécification faible (sans GPU), mémoire d'un outil changé (petit GPU), effacement réel (petit GPU). Le reste ensuite.
