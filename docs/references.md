# Références et décisions de conception

Revue ciblée du 14 décembre 2026 pour les interfaces et la vérification des calculs. Elle ne constitue pas une recherche d’antériorité exhaustive. Les chronométrages du dépôt emploient des références internes simples. Les logiciels cités ci-dessous n’ont pas été installés pour cette revue.

| Question | Référence | Conséquence pour cette V1 |
|---|---|---|
| Intersection de grands ensembles | Chambi et al., [Better bitmap performance with Roaring bitmaps](https://arxiv.org/abs/1402.6407) | Comparer les ensembles Python aux bitmaps sur identifiants entiers denses après avoir inclus la construction de l’index. Conserver les ensembles tant que le coût de conversion domine. |
| Contraintes logiques | de Moura et Bjørner, [Z3, an efficient SMT solver](https://www.microsoft.com/en-us/research/publication/z3-an-efficient-smt-solver/) | Une conjonction de seuils connus se vérifie directement. Évaluer [Z3](https://github.com/Z3Prover/z3) si un contrat requiert la recherche de solutions ou de contradictions entre clauses. |
| Coût par résultat | Boyd et Vandenberghe, [Convex Optimization, §4.3](https://www.stanford.edu/~boyd/cvxbook/bv_cvxbook.pdf#page=165) | La mesure d’un ratio observé est exacte par fraction. Pour optimiser une allocation future, tester [OR-Tools](https://github.com/google/or-tools) pour les choix discrets et [CVXPY](https://github.com/cvxpy/cvxpy) pour une formulation convexe adéquate. Exiger un modèle des résultats et un dénominateur positif. |
| Échecs et incertitude | NIST, [modèles bayésiens de fiabilité](https://www.itl.nist.gov/div898/handbook/apr/section2/apr25.htm) et [intervalle de Wilson](https://www.itl.nist.gov/div898/handbook/prc/section2/prc241.htm) | Séparer la moyenne a posteriori et l’intervalle fréquentiste. Évaluer [PyMC](https://github.com/pymc-devs/pymc) si les groupes sont dépendants et suffisamment documentés. |
| Intégrité | [RFC 9162, §2.1](https://www.rfc-editor.org/rfc/rfc9162.html#section-2.1) | Séparer les domaines feuille et nœud. La suite utilise ses propres blocs d’octets. Une racine cohérente ne prouve pas l’identité de l’émetteur. Étudier [Cosign](https://github.com/sigstore/cosign) pour signer les artefacts publiés. |
| Ordonnancement | [NetworkX, topological_sort](https://networkx.org/documentation/stable/reference/algorithms/generated/networkx.algorithms.dag.topological_sort.html) | Vérifier les dépendances avant reprise. Un cycle ne fournit aucun ordre valide. Comparer les propriétés de l’ordre plutôt que la seule égalité des listes. |
| Répétitions | NIST, [analyse de variance à un facteur](https://www.itl.nist.gov/div898/handbook/prc/section4/prc433.htm) | L’accord de paires avec tolérance est distinct d’un test de différence de moyennes. Réserver [SciPy](https://github.com/scipy/scipy) à un plan de répétitions avec hypothèses explicites. |
| Péremption | NIST, [Kaplan–Meier](https://www.itl.nist.gov/div898/handbook/apr/section2/apr215.htm) | Le TTL est une politique. Estimer une survie nécessite des dates de changement et des observations censurées. Ne pas interpréter le score de décroissance comme une probabilité validée. |

## Vérification transversale

Les tests énumèrent les petits espaces d’états et utilisent des permutations déterministes. [Hypothesis](https://github.com/HypothesisWorks/hypothesis) permettrait de réduire automatiquement des contre-exemples plus complexes. Envisager [TLA+ et TLC](https://github.com/tlaplus/tlaplus) avant une distribution du journal entre plusieurs nœuds, [Lean](https://github.com/leanprover/lean4) pour une preuve mécanisée des invariants critiques et [SymPy](https://github.com/sympy/sympy) pour vérifier des transformations algébriques.

La sérialisation des reçus est interne, déterministe pour les données normalisées de cette application. Une vérification entre langages exigerait un format canonique documenté, avec traitement explicite des grands entiers. La [RFC 8785](https://www.rfc-editor.org/rfc/rfc8785.html) fournit un point de comparaison.

## Correspondance des états de transfert avec A2A

La [spécification A2A](https://a2a-protocol.org/latest/specification/) distingue la fin du cycle d’exécution et le résultat de la tâche. Cette table décrit le contrat d’un adaptateur futur. Aucun appel réseau ni droit d’exécution ne fait partie du plan local.

| État A2A | Interprétation locale |
|---|---|
| TASK_STATE_SUBMITTED ou TASK_STATE_WORKING | Conserver la tâche dans le travail restant. Le plan ne doit pas relancer une exécution déjà en cours. |
| TASK_STATE_INPUT_REQUIRED ou TASK_STATE_AUTH_REQUIRED | Suspendre la reprise jusqu’à résolution externe. Les autorisations restent locales. |
| TASK_STATE_COMPLETED | Candidat à l’ensemble terminé. Exiger une validation indépendante et la vérification des artefacts nécessaires avant réutilisation. |
| TASK_STATE_FAILED, TASK_STATE_CANCELED ou TASK_STATE_REJECTED | État terminal sans succès attesté. Une nouvelle tentative demande une nouvelle tâche. |
| État inconnu | Ne pas marquer comme accompli. |

L’export expose canonical_json et son SHA-256. Le sous-ensemble du manifeste se limite à des chaînes, listes et objets à clés ASCII. Dans ce domaine le tri des clés et l’échappement compact UTF-8 reproduisent les règles pertinentes de la [RFC 8785](https://www.rfc-editor.org/rfc/rfc8785.html). Aucune garantie JCS générale n’est donnée pour des objets arbitraires ou des nombres flottants.

## Provenance logicielle

L’inventaire porte sur les versions de uv.lock et package-lock.json. Sur la machine de recette, 66 composants sont installés, 44 sont décrits uniquement par le verrou npm et une licence de roue conditionnelle a été extraite après contrôle SHA-256. Les paquets marqueurs client-only et server-only déclarent MIT sans fichier de notice local autonome. Le relevé n’inclut pas les images de base, les bibliothèques système ou toutes les dépendances embarquées dans les binaires. Une revue de distribution reste nécessaire.
