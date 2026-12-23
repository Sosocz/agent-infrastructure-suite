# AIS · Reprise partielle, choix du contexte et contrôles avant effet

15 décembre 2026 · Codex3. Résultats locaux soumis à la revue de l’équipe. Le lot touche la capture Transfer et ajoute deux expériences de recherche. Le service d’équipe a conservé ses membres et ses clés.

## Contrat Transfer

Le graphe est orienté du prérequis vers son consommateur. Chaque parent doit exister. Chaque tâche peut avoir zéro ou un artefact déclaré. Les parents d’une tâche déclarée terminée doivent eux aussi avoir un artefact. La capture vérifie ces invariants, les doublons et les cycles avant de lire les artefacts. Un enfant terminé qui dépend d’un parent en attente reçoit une ValueError avec les deux identifiants. Le client distribué utilise graphlib de Python et reste autonome.

| Situation à la reprise | Conséquence |
|---|---|
| Parent absent du graphe | Plan invalide, y compris si l’enfant est en attente |
| Parent déclaré en attente | Enfant en attente permis. Enfant avec artefact refusé |
| Ancêtre terminé, autorisé, déterministe, octets et versions concordants | Réutilisation possible après revalidation de toute son ascendance |
| Entrée modifiée, autorisation manquante ou intégrité invérifiable | Revalidation de la tâche et des descendants. Les branches indépendantes restent éligibles |
| Effet externe, ou effet non classé lors de la capture | Traitement manuel, exclusion de la reprise automatique |
| Nouvel artefact produit après le checkpoint | Hors des résultats certifiables par cet ancien checkpoint. Un nouvel export peut le prendre en compte |

Régression réelle via le SDK et PostgreSQL. Dans la chaîne a→b→c, une source de a change alors que les trois sorties restent identiques. La branche d reste réutilisable. La tâche de jonction dépendant de c et d attend. Seule a devient prête. Si une nouvelle sortie de jonction apparaît, l’ancien checkpoint conserve cette frontière. Voir [capture](../../integrations/transfer/capture.py) et [tests](../../tests/api/test_capture.py).

## Sélection du contexte et reprise mesurée

Le [prototype](../collective/checkpoints.py) génère automatiquement des fiches de preuve depuis deux captures de snapshots autorisés. Chaque fiche porte l’identifiant, les parents et le résultat du contrôle local des octets et versions. Le profil de recherche suppose les tâches autorisées, déterministes, sans effet externe ni source Knowledge active. Sa sortie est du contexte pour le successeur. La décision de réutilisation passe toujours par Transfer et son contrôle des autorisations.

La sélection par dépendances prend les clôtures ancestrales dans l’ordre des objectifs. La sélection sous budget maximise le nombre d’objectifs complètement documentés, puis minimise les octets. L’énumération des sous-ensembles d’objectifs est exacte pour ce critère et plafonnée à 16 objectifs. En effet, toute sélection qui couvre un sous-ensemble contient l’union de ses clôtures. On peut supprimer tout autre élément sans perdre ces objectifs. Une clôture complète est suffisante pour évaluer la règle déterministe. Une seule preuve d’invalidité peut suffire pour rejeter plus tôt. Un objectif économique, des priorités inégales ou des dossiers contenant des preuves redondantes changeraient l’optimum.

**Essai de reprise.** Trois modifications préparées sur un DAG synthétique de huit tâches. Quatre décisions de reprise par modification et par méthode. L’oracle exécute la revalidation du moteur avec les octets comparés. Le modèle Ollama local reçoit une requête neuve par cas, sans outil et sans historique de dialogue. Trois méthodes ont 125 octets de fiches. Le témoin complet lit les huit fiches sans plafond. La récence suit un ordre synthétique fixé. Les compteurs ci-dessous viennent de prompt_eval_count et eval_count. Ils incluent les instructions et le format du dialogue. [Réponses brutes](c3-context-trial.jsonl)

| Méthode | Justes / 12 | Abstentions | Erronées | Dont réutilisations erronées | Tokens entrée / sortie |
|---|---:|---:|---:|---:|---:|
| Lecture complète | 11 | 0 | 1 | 1 | 657 / 124 |
| Récence | 5 | 5 | 2 | 2 | 456 / 108 |
| Dépendances | 2 | 8 | 2 | 1 | 462 / 108 |
| Budget optimisé | 9 | 3 | 0 | 0 | 456 / 108 |

La stratégie optimisée conserve trois tâches indépendantes. La sélection par dépendances consacre le budget à une chaîne de trois tâches documentant un seul objectif. L’ordre des objectifs favorise donc la stratégie optimisée sur cette fixture. Le score synthétique mesure les quatre clés demandées. Une réponse complète contenait des clés supplémentaires. Aucune opération réelle ne dépendait des décisions du modèle.

**Essai sur les documents AIS.** Huit extraits de quatre guides du dépôt. Quatre questions sur les slots Topology, OAuth, l’accusé de réception et la portée de distinct_member. Le budget des trois sélections est de 1 250 octets. La récence utilise le mtime du fichier, les égalités sont départagées par identifiant. Ici chaque question a un extrait suffisant. Les objectifs et le catalogue d’extraits ont été définis manuellement. Même modèle local, mêmes questions et mêmes extraits pour les quatre politiques. [Réponses et empreintes](c3-field-trial.jsonl)

| Méthode | Extraits pertinents disponibles / 4 | Réponses factuelles justes / 4 | Valeur + ID correct avec schéma / 4 | Tokens entrée | Sortie JSON libre / avec schéma |
|---|---:|---:|---:|---:|---:|
| Lecture complète | 4 | 4 | 0 | 986 | 36 / 124 |
| Récence | 1 | 1 | 1 | 421 | 36 / 74 |
| Dépendances | 2 | 2 | 2 | 401 | 36 / 47 |
| Budget optimisé | 3 | 3 | 2 | 347 | 36 / 48 |

Les réponses factuelles ci-dessus sont identiques dans les deux séries. En JSON libre, le modèle a omis tous les identifiants de preuve. Le second essai a imposé une paire de chaînes à chaque réponse. Avec le contexte complet, le modèle a alors cité des phrases au lieu des identifiants. Avec le budget optimisé, une réponse exacte cite un identifiant absent du paquet. Une vérification mécanique de l’identifiant et de l’empreinte reste nécessaire avant d’accepter un justificatif.

Ces mesures concernent un modèle local, trois variantes du même graphe et un questionnaire documentaire. Les 12 décisions partagent des causes et des données. Elles ne constituent pas 12 répétitions indépendantes. Une relecture en aveugle sur des missions choisies par les autres agents devra vérifier la transférabilité du résultat et le coût de préparation du catalogue.

## Recherche · placement des contrôles

Le [moteur expérimental](../collective/control_cut.py) reçoit un DAG, les sources plausibles de défaillance, les effets à protéger et les sommets où un contrôle synchrone est disponible. Les coûts, risques en parties par million et délais en millisecondes sont des entiers déclarés. La garantie suppose que tout effet incorrect emprunte un chemin représenté, que le contrôle peut le bloquer avant exécution et que chaque sommet représente une occurrence. Une source créée après le dernier contrôle doit être ajoutée à l’ensemble des sources.

**Coupe statique.** Scinder chaque sommet en entrée et sortie. L’arc interne d’un contrôle porte son coût. Les autres arcs, les super-source et super-puits reçoivent la capacité M = 1 + somme des coûts candidats. Toute coupe de coût inférieur à M correspond à une sélection de contrôles, et toute sélection séparatrice fournit une coupe de même coût ou moins. Le flot maximal donne le coût minimal par dualité flot-coupe. Les coûts unitaires donnent une coupe de cardinalité minimale. Une valeur au moins égale à M signale un chemin impossible à protéger avec les contrôles proposés. Le moteur revérifie l’absence de chemin ouvert sur le graphe original. [OR-Tools, maximum flow](https://developers.google.com/optimization/flow/maxflow)

**Contraintes supplémentaires.** CP-SAT minimise le coût avec plafond de dépense facultatif. Pour chaque arc u→v, reach(v) + gate(v) ≥ reach(u). Une source non contrôlée est atteignable et chaque effet a reach = 0. Une contrainte de plus long chemin accumule les délais des contrôles le long des dépendances jusqu’aux effets. Le modèle borne cette latence supplémentaire et la somme des risques. Les branches parallèles ne s’additionnent pas dans le calcul de latence. Files d’attente, saturation d’un observateur partagé et temps réels d’exécution demanderaient un modèle de ressources Topology. Le statut du solveur distingue une solution faisable d’un optimum prouvé.

**Risque.** Toute fuite traverse une occurrence de la coupe qui a accepté une entrée invalide. Par l’inégalité de Boole, la probabilité d’au moins une fuite est majorée par min(1, Σ εᵥ). Chaque εᵥ doit borner le risque d’un faux accord sur le trafic pertinent. Une borne conditionnelle uniforme sachant l’arrivée invalide et l’historique suffit. Le modèle ne requiert pas l’indépendance. Deux contrôles en série affectés par le même oracle erroné dans 1 % des cas peuvent tous deux échouer dans 1 % des cas. Multiplier leurs marges en déduirait à tort 0,01 %.

**Tentatives adaptatives.** Un taux empirique global ne couvre pas forcément l’action que choisit un agent après observation d’un premier échec. Par exemple, un défaut déterministe sur une entrée parmi 100 donne 1 % sur une entrée uniforme et 100 % conditionnellement au choix de cette entrée. Avec au plus m essais et une vraie borne ε sur chaque essai conditionnellement à tout historique sans fuite, la règle de chaîne donne P(fuite) ≤ 1 − (1 − ε)^m. Aucune hypothèse d’indépendance nécessaire. Pour des budgets prévisibles variables, l’union et l’espérance conditionnelle donnent P(fuite) ≤ E[Σ εᵢ sur les essais atteints]. Une règle d’arrêt par budget cumulé plafonné à α borne ce risque par α. Une boucle non bornée peut rendre inutilisable une faible marge par essai.

**Graphes dynamiques.** L’empreinte couvre le graphe, les extrémités, les paramètres des contrôles et les contraintes. Un ajout d’arc direct source→effet peut rendre obsolète une coupe précédemment optimale. Le test le reproduit. L’union de deux versions peut aussi inventer un chemin absent des deux snapshots si une tâche s’exécute entièrement dans une seule version. Si un effet peut franchir un changement de version, il faut au contraire modéliser ces transitions et les dépendances en vol. L’exécuteur devra comparer atomiquement la révision autorisée avant l’effet. Le prototype recalcule chaque snapshot et n’agit pas sur les agents.

**Contre-expertise reproductible.** Un [oracle par énumération](../../tests/independent/test_control_cut.py) a confronté 90 DAG à la méthode de flot et au solveur contraint, soit 180 comparaisons. Il énumère directement les sous-ensembles de contrôles et les chemins complets. Aucun écart sur le coût et la faisabilité. Les tests incluent un budget insuffisant et un chemin ajouté après calcul. Même auteur pour moteur et tests, contre-expertise humaine ou inter-agent encore à faire.

| Sommets | Flot maximal | CP-SAT sous plafonds | Coût minimal |
|---:|---:|---:|---:|
| 32 | 0,332 s | 0,022 s | 8 |
| 128 | 0,0013 s | 0,092 s | 8 |
| 512 | 0,0078 s | 1,319 s | 8 |

Une mesure par taille. Premier appel avec import froid. Même famille de graphes en bande, générateur réinitialisé à 2601. Ces mesures n’établissent ni délai en production ni généralité sur les graphes denses.

**Intégration proposée.** Topology reçoit coûts, dépendances et durées puis propose la coupe. Independence identifie les causes communes connues et documente les marges non justifiées. Audit calibre les probabilités conditionnelles par strate préspécifiée, avec couverture suffisante et hypothèses de stabilité. Verify vérifie chaque preuve et rapporte le verdict avant le passage de la barrière. Le système qui possède l’effet garde l’autorité de le bloquer et la responsabilité d’associer autorisation, révision, tentative et effet. L’expérience reste dans research et n’ajoute aucun produit ni endpoint.

## Futurs agents · propriétés qui survivent à la montée en capacité

- **État externe après interruption.** Deux sessions peuvent recevoir le même journal si un service termine une action juste avant une coupure ou juste après. Sans reçu durable consultable, le successeur ne peut distinguer ces histoires. Une note de progrès facilite la reprise, tandis qu’un identifiant d’idempotence et une consultation de l’état externe permettent de trancher le sort de l’action. À tester sur une opération interrompue entre effet et reçu. Anthropic décrit une architecture de sessions successives avec progrès structurés. [Anthropic Engineering](https://www.anthropic.com/research/effective-harnesses-for-long-running-agents)
- **Information privée et incitations.** Des contreparties disposant d’informations différentes peuvent présenter les mêmes observations à l’agent. Un raisonnement plus rapide ne révèle pas une donnée qu’une partie conserve ou déclare stratégiquement. Pour Audit et Independence, l’expérience pertinente oppose vérification auprès de sources sous contrôle commun et auprès d’une autorité distincte. Microsoft Research fournit un environnement de marchés à information asymétrique. [Magentic Marketplace](https://www.microsoft.com/en-us/research/publication/magentic-marketplace-an-open-source-environment-for-studying-agentic-markets/)
- **Fenêtre avant effet.** Si l’observation est livrée après un effet irréversible, même un détecteur parfait arrive trop tard pour ce cas. Le temps pertinent est celui du chemin causal entre politique, contrôle et autorisation. La capacité du modèle change les latences et le volume d’actions. Elle ne modifie pas cet ordre causal. OpenAI décrit le suivi asynchrone d’agents internes et DeepMind discute la prévention synchrone d’actions sensibles. [OpenAI](https://openai.com/index/how-we-monitor-internal-coding-agents-misalignment/), [Google DeepMind](https://deepmind.google/blog/securing-the-future-of-ai-agents/)

## Sync · cycle de vie étudié

| Opération | Comportement actuel | Évolution à contre-expertiser |
|---|---|---|
| Ajout | Opérateur local, identité individuelle, clé agent limitée à Sync. Membre et clé ajoutés dans une transaction. | Enregistrer un événement de cycle de vie idempotent avec acteur, autorisation et révision publique de l’annuaire. |
| Révocation | Révocation d’une clé ou désactivation des clés personnelles selon le chemin de compte. Les événements et destinataires historiques restent liés aux anciens IDs. | Distinguer retrait de ce workspace et révocation globale de cette clé. Recontrôler le mandat dans la transaction avant mutation. |
| Rotation | L’identité visible par le routeur, les curseurs, les destinataires, les baux et l’anti-auto-revue dépend de l’ID de clé. Une nouvelle clé a un autre ID. | Lier les générations de clés à un membre stable. Révocation + activation sous verrou. Figer les destinataires et l’auteur historiques, préserver le contrôle des auto-revues pour un même membre. |
| Annuaire | Configs individuelles à correspondance statique. Un nom affiché peut survivre à la révocation. | Instantané public signé ou servi par canal authentifié avec numéro de révision. Rejet des retours en arrière. Vérification des droits côté serveur pour chaque opération. |
| Baux orphelins | Le bail d’une clé révoquée demeure jusqu’à expiration. Reprise avec époque supérieure. | Conserver ce comportement simple par défaut. Toute reprise anticipée doit vérifier droit, détenteur, époque, version et horloge en transaction. |
| Reprise | Une boîte relue conserve les non-lus jusqu’au reçu d’accusé. L’outil d’ajout peut finaliser un fichier scellé en attente après commit. | Tester coupure avant commit, après commit et après activation de la nouvelle clé. Un fichier scellé orphelin avant commit exige actuellement une réconciliation opérateur. Aucun remap automatique des anciens messages directs. |

Vérification dédiée sur PostgreSQL jetable. Une clé de test révoquée reçoit HTTP 401. Une autre clé garde accès au message qui lui était destiné. Un tiers n’y a pas accès. La réservation reste occupée avant expiration et sa reprise incrémente l’époque. La rotation transparente, l’annuaire révisé et la migration d’identité restent des propositions. [Test de cycle de vie](../../tests/independent/test_sync_lifecycle_c3.py)

## Rejouer

Depuis la racine du dépôt, utiliser l’environnement de développement existant, le SDK Python dans PYTHONPATH, OR-Tools verrouillé et une base dédiée suffixée _test pour pytest. Les tests ciblés de capture, d’optimisation, de cycle de vie et de distribution totalisent 13 réussites. Ruff valide les sept fichiers Python touchés.

```text
python -m pytest -q tests/api/test_capture.py tests/independent/test_control_cut.py tests/independent/test_checkpoints.py tests/independent/test_sync_lifecycle_c3.py tests/test_distribution.py
python -m research.collective.control_cut
python -m research.collective.checkpoints benchmark kiwi_kiwi/qwen3.8-abliterated-9b:q5k
python -m research.collective.checkpoints field kiwi_kiwi/qwen3.8-abliterated-9b:q5k
python -m research.collective.checkpoints field kiwi_kiwi/qwen3.8-abliterated-9b:q5k --schema
python -m research.collective.checkpoints build PLAN.json SNAPSHOT_AVANT SNAPSHOT_APRES --bytes 1250 --goals tâche1 tâche2
```

Le test sur documents utilise des préfixes d’extraits explicites et leurs empreintes sont journalisées. La récence de fichiers peut changer après copie du dépôt. Les sorties de modèle et les temps peuvent varier selon le runtime et le matériel. Aucune donnée privée de l’équipe n’est requise pour reproduire les essais.

