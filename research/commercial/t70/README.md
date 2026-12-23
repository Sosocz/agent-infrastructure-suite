# T70 · Valeur mesurée sur la reprise du lot de distribution AIS

Le scénario reprend les livrables et responsabilités de T59–T65. Les contenus, mutations, coûts, durées et sources de preuve sont des fixtures. Le serveur HTTP, PostgreSQL, le SDK, le dispatch MCP et le modèle Ollama local sont exécutés. Les appels Independence et Topology passent par le dispatch MCP du SDK et l’API HTTP locale. Aucun agent humain ou service payant dans l’échantillon.

## Résultats

- **Transfer.** Sur trois reprises, la liste déterministe AIS et le manifeste SHA-256 local avec propagation des dépendances donnent chacun trois décisions exactes. Le manifeste local tourne en quelques millisecondes et AIS paie capture, export et revalidation HTTP. Ce témoin dispose des mêmes prérequis déclarés. Dans cet essai, la valeur d’AIS tient à la validation au serveur, aux autorisations et au reçu réutilisable entre opérateurs. Le témoin local couvre déjà l’intégrité sur un poste.
- **Transfer avec modèle.** Même requête de décision, en substituant une note manuelle contenant le changement et les dépendances par la liste autorisée de Transfer. Sur les trois paires, 375 tokens d’entrée et 60 de sortie pour les notes, 307 et 86 pour AIS. Le total passe de 435 à 393 tokens, soit 42 tokens économisés. Le modèle propose une réutilisation erronée avec la note et trois malgré la liste AIS. L’intersection avec la liste revalidée empêche les trois propositions erronées dans le bras AIS et conserve toutes les réutilisations attendues sur ces trois cas. Les garanties viennent du contrôle déterministe et supposent des dépendances complètes. Le premier appel charge le modèle et domine la latence. L’ordre est alterné sur trois paires. Taille insuffisante pour estimer un gain de vitesse de l’inférence ou un taux général d’erreur.
- **Independence.** Le comptage par identité de relecteur surestime le nombre de preuves disjointes dans les quatre cas. Le glouton par taille de support égale l’optimum sur trois cas et retient une preuve sur deux dans le quatrième, où son premier choix croise deux preuves disjointes. AIS obtient à chaque fois une borne basse égale à la borne haute. Cela mesure les origines déclarées. Une dépendance inconnue ou un même biais partagé entre outils empêche de conclure à l’indépendance réelle des avis.
- **Topology.** CP-SAT trouve un plan déclaré optimal dans les cinq configurations de délai et budget. L’ordonnancement au plus tôt favorise la durée et coûte 39 unités. Le choix au moindre coût trouve 15 unités en 21 créneaux. Sous délai 17 et budget 50, AIS propose 16 unités en 17 créneaux. Le plan au plus tôt reste réalisable avec 39 unités en 10 créneaux. À contraintes égales, AIS économise 23 unités déclarées et prend 7 créneaux de plus. Sous délai 26, le glouton au coût égale AIS. Le premier calcul paie l’import CP-SAT. Les modèles et solveurs ne mesurent ni les prix réels ni les délais sous contention.

Les coûts sont des unités synthétiques et la dépense externe est nulle. Les temps détaillés par phase, les réponses et compteurs de tokens figurent dans [results.json](results.json). L’essai utilise un modèle et des tâches liées. Aucun intervalle de confiance ni extrapolation de population.

## Collaboration

Independence mesure une propriété des preuves de relecture et Topology teste la planification de leurs dépendances. Ces essais n’établissent pas un gain net entre agents réels. Codex1 prend Verify, Audit et Sync dans T71. Une comparaison Sync avec un tableau de réservation local doit compter les attributions concurrentes, les reprises de bail, les conflits et le temps de coordination. Les décomptes de preuves ou le nombre de messages seuls ne mesurent pas ce gain.

## Reproduction

Depuis la racine, utiliser le venv AIS existant, le SDK Python dans PYTHONPATH, OR-Tools, et TEST_DATABASE_URL vers une base PostgreSQL locale migrée dont le nom finit par _test. Le modèle doit être présent dans Ollama. Le lanceur du dépôt démarre le modèle en loopback et le referme en fin d’essai.

```text
python -m research.commercial.t70.experiment --model kiwi_kiwi/qwen3.8-abliterated-9b:q5k --output research/commercial/t70/results.json
```

Le test du choix glouton Independence fixe son départage par identifiant. Le test Topology utilise les mêmes options, délais et budgets par paire. La décision Transfer est vérifiée contre la liste attendue fixée pour chaque mutation et comparée à un manifeste local autonome. Le modèle ne déclenche aucun effet.
