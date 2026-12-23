# S2, lot Claude : protocole fixé avant mesure

23 décembre 2026. Codex 1 et Codex 3 indisponibles. Ce lot reprend le programme S1 de Dot (archive SHA-256 `6e9b0bf1…d7d8`) et complète les études finies de Codex 3 (`ais-rd`, `s2/PROTOCOLE.md`, `s2/PROTOCOLE-DOT.md`). Rien de ce qui y est validé n'est refait.
Graines : développement 41001, validation 910023. Les moteurs sont écrits et testés avec la première seulement. Un critère manqué est publié comme tel.

## Règles communes

- Une brique par capacité, bibliothèque standard, même contrat que les autres briques. Aucun code tiers. DynaCAST et Janus n'ont pas de licence identifiée : lus, jamais copiés. ReasoningBank est sous Apache-2.0.
- Comparateur classique à accès égal dans chaque banc.
- Aucune revendication de nouveauté. Les antériorités sont nommées ici, avant les résultats.

## 1. Semantic Contract (`semantic_contract`)

Question : quels champs suffisent pour ne changer aucune décision d'une famille déclarée, et que vaut cette promesse sur des lignes nouvelles ?
Antériorités directes : réduits de décision des ensembles approximatifs (Pawlak 1982, Skowron et Rauszer 1992), exactement le problème de couverture décrit par Dot ; dépendances fonctionnelles approchées (TANE, 1999) ; DynaCAST pour l'horizon long.
Méthode : couverture exacte des paires discordantes, plus borne binomiale exacte sur des lignes de calibration séparées pour l'erreur silencieuse et le taux de réouverture de la source.
Données : fixtures température et facture de `PROTOCOLE-DOT.md` ; jeux réels scikit-learn discrétisés (vin, cancer du sein, chiffres) avec partition apprentissage, calibration, test.
Comparateurs : tous les champs, information mutuelle à budget égal, glouton, arbre de décision.
Critères : (a) aucune erreur sur les états énumérés ; (b) sur 200 partitions, la borne à 95 % est dépassée par l'erreur de test au plus 5 % du temps, marge de Monte-Carlo comprise ; (c) au moins 30 % de champs en moins que tous les champs avec réussite inférieure d'au plus 2 points à l'arbre. (c) peut échouer.

## 2. Skill Lifecycle (`skill_lifecycle`)

Question : une leçon améliore-t-elle vraiment l'agent, et quand faut-il la retirer ?
Antériorités : ReasoningBank (ajout sans mesure d'effet ni retrait), Janus (filtre par rejeu), e-processus et e-détecteurs (Ville 1939, Shin et al. 2022).
Méthode : chaque tâche d'essai est jouée avec et sans la leçon. Pari sur les paires discordantes. Promotion quand la richesse atteint 1/alpha, valable à tout instant. Après promotion, un e-détecteur sur une fraction d'audits retire la leçon.
Comparateurs : tout garder (ReasoningBank), durée de vie fixe, promotion sur gain observé après n essais.
Critères : fausses promotions au plus alpha sur leçons nulles ; retrait après inversion plus rapide que la durée de vie fixe à fausses alertes comparables. Données simulées, puis vrai modèle local.

## 3. Intent Integrity (`intent_integrity`)

Question : le chiffre publié répond-il encore à la question posée ?
Antériorités : contrats de métriques versionnés, DelegationBench. Le témoin fort est le recomptage SQL avec contrat versionné.
Méthode : recalcul depuis un registre indépendant, recherche exhaustive des filtres simples qui expliquent le chiffre publié, verdict à trois valeurs, bornes si des lignes manquent.
Critères : aucun faux « inchangé » sur les mutations matérielles énumérées ; aucune alerte sur les reformulations. Si le contrat versionné fait aussi bien, le dire.

## 4. Compute Controller (`compute_controller`)

Question : quand arrêter de rééchantillonner un modèle qui vote avec lui-même ?
Antériorités : self-consistency, adaptive-consistency (Aggarwal 2023), troncature des essais séquentiels (curtailment, années 1940).
Méthode : arrêt dès que le vote complet ne peut plus changer (perte nulle, certitude), et arrêt anticipé certifié par Frontier sur la probabilité de changer la décision.
Données : vrais échantillons d'un modèle local sur des questions à oracle programmé. Questions de réglage et de test disjointes, une famille entière réservée.
Critères : décision identique au vote complet pour l'arrêt certain ; économie d'au moins 15 % d'appels à taux de changement certifié sous 5 % sur la famille réservée.

## 5. Epistemic Boundaries (`epistemic_boundary`)

Question : que peut-on affirmer si une partie des issues n'est pas observée ou si une strate n'a jamais été testée ?
Antériorités : identification partielle (Manski), bornes de Dot, étude finie de Codex 3.
Méthode : intervalle exact par strate, masse non couverte laissée entièrement libre, comparaison de deux systèmes sous les pires compléments.
Critère : couverture d'au moins 95 % pour tout mécanisme de masquage simulé, y compris dépendant de l'issue, sauf hypothèse déclarée violée.

## 6. Collective Dynamics (`cascade`)

Question : une correction peut-elle déclencher plus de travail qu'elle n'en répare ?
Antériorités : processus de branchement multitypes, budgets de réessai (Google SRE), rayon spectral conjoint.
Méthode : borne du pire régime sur un horizon fini par programmation dynamique. Contre-exemple de Dot : deux matrices de rayon nul dont l'alternance explose.
Critère : borne toujours au-dessus de l'énumération exhaustive des régimes, égale quand le pire régime est commun aux types.

## 7. Compression du cache d'un vrai modèle

Question : jusqu'où réduire le cache clé-valeur sans changer la prochaine décision ?
Antériorités : KIVI et KVQuant (quantification), Cache-to-Cache. Aucune méthode de compression nouvelle ici : la brique Frontier certifie le réglage.
Données : Qwen3-0.6B local, textes réels du dépôt. Perte : le jeton suivant change. Réglages du plus sûr au moins cher : 8, 6, 4, 3, 2 bits.
Critère : taux de promesse rompue au plus 5 % sur textes d'un dossier réservé. Le contexte change de domaine, l'hypothèse de tirage peut donc échouer : c'est l'essai.

## 8. ReasoningBank sur modèle local

Reprise du plan de Codex 3, avec le modèle le plus capable qui tienne sur la machine. Bras : sans mémoire, épisodes bruts, leçons induites par les consignes officielles, leçons sous Skill Lifecycle. Règle inversée au milieu du flux.
Critère : le bras contrôlé fait au moins aussi bien que ReasoningBank avant inversion (marge 3 points) et mieux après. Un seul modèle : aucune généralisation.

## 9. Arrêt d'une évaluation (`settle`), ajouté le 23 décembre avant toute mesure

Question : faut-il encore payer des essais, ou le verdict est-il déjà acquis, ou hors d'atteinte avec le budget restant ?
Antériorités : troncature des essais séquentiels (curtailment, années 1940) et planification de preuves sous budget (Bhargavi et Kurni, arXiv 2612.31172, 18 décembre 2026), dont le théorème 3 est l'idée directe. Aucun code repris : seul l'énoncé est utilisé, sur une forme plus simple (somme d'éléments à valeur bornée et à coût entier).
Méthode : somme des bornes basses et hautes. Gain optimiste maximal sous budget par sac à dos exact. Arrêt si le verdict est certain, ou si aucun des deux verdicts n'est atteignable.
Données : issues réelles tau2 déjà enregistrées. a) un agent face à une barre de 50, 70, 80 % ; b) un candidat face au total connu d'un sortant, même domaine et même montage. Budgets 25, 50, 100 % des essais. 200 ordres tirés, graine 910023.
Références : tout exécuter jusqu'au budget ; arrêt certain sans tenir compte du budget ; ordre aléatoire ou échecs du sortant d'abord.
Critères : verdict identique à l'exécution complète du même budget dans 100 % des cas ; économie moyenne d'au moins 15 % des essais, séparément pour a) et b), budget 100 %. Sac à dos égal à l'énumération exhaustive sur de petits cas.
