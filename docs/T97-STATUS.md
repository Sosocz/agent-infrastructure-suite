# État T92 à T97 · 22 décembre 2026

Six lots ajoutés au socle AIS : conclusions corrigibles, autonomie graduée, connaissances fédérées, sélection de contexte, copies vérifiées, statistiques privées. Tout tourne en local. Le programme complet n’est pas terminé : aucun concept ne dépasse le niveau 5 sur 8, faute de missions externes et de revue de sécurité indépendante.

- États, niveaux et preuves des 22 concepts et 31 capacités : [MATRIX-T97.md](MATRIX-T97.md)
- Guide avec exemples exécutés par les tests : [correctable-knowledge.md](correctable-knowledge.md)
- Spécifications formelles : [specs-t97.md](../research/program/specs-t97.md)

## Écarts signalés au départ

| Écart | État |
|---|---|
| Migration 0012 présente, contrôles restés sur 0011 | Corrigé. Révision attendue définie une seule fois, dans `backend/__init__.py`. Schéma actuel 0013. |
| Routes causales absentes de l’OpenAPI | Corrigé. OpenAPI et référence régénérées, 211 chemins. |
| Counterfactual déclaré absent | Corrigé. Routes, SDK et MCP présents, état passé à partiel. |
| Aucun test global de la copie courante | Fait, voir plus bas. |
| Qualification externe insuffisante | Toujours ouvert. |

Deux empreintes JSON canoniques différentes coexistaient. Elles sont réunies dans `backend/canonical.py`, avec les mêmes octets qu’avant.

## Résultats mesurés

Les hypothèses étaient écrites avant la première exécution. Les scripts sont dans `research/program/`, les résultats bruts dans `research/program/results/`.

| Lot | Vrai | Faux ou défavorable |
|---|---|---|
| T92 conclusions | Verdicts égaux au recalcul complet. Seules les conclusions dépendantes sont évaluées, 30 sur 1 200. | Pas de gain de temps à 1 200 conclusions : 39 ms contre 35 ms. |
| T93 autonomie, simulation | Agent au seuil de risque : 4 % de promotions injustifiées, contre 33 % et 100 % pour deux règles courantes. Agent sûr : coût 2 467 contre 4 000. | Sous dérive, « 30 succès de suite » coûte moins, 3 446 contre 4 646. Un test fixe à 300 essais fait jeu égal au seuil. |
| T94 fédération, trois processus locaux | 1 000 faits à deux sauts en 0,81 s. Émetteur contradictoire détecté partout. Arrêt 4,05 s après un silence, limite de 4 s. | Le premier essai a échoué sur la diffusion de la preuve. Correction faite, essai conservé. |
| T95 contexte | À 10 % du volume, le passage utile est gardé dans 68 % des cas, contre 17 % par troncature. | MiniLM fait mieux, 79 %. La fusion des deux ne le dépasse pas. |
| T96 copies, pannes injectées | Aucun contenu altéré accepté, contre 41 sur 800 sans contrôle. p99 de 41 ms contre 251 ms. | 1,15 requête par lecture. Premier essai nul : l’altération injectée ne changeait rien. |
| T97 confidentialité, attaquant simulé | Réussite de l’attaquant de 57 à 60 %, borne 61 %. Sans registre, 100 % après 200 réponses. | À rho 0,001, un comptage se trompe de 17,5 en moyenne. |

## Tests

| Suite | Résultat |
|---|---|
| Python complète, quatre parts en parallèle, PostgreSQL 17 | 1057 réussites, 0 échec, 1 ignoré sur 1058 |
| Guide et matrice, écrits pendant la suite et lancés ensuite | 5 réussites sur 5 |
| TypeScript | 12 réussites sur 12 |

Test ignoré : `test_profiles` (requires isolated v2 interpreter).

Les rapports XML sont dans [research/validation/t97](../research/validation/t97). La base de départ comptait 976 réussites, 14 échecs et 1 test ignoré sur 991.

La montée de version depuis T85, schéma 0011 vers 0013, conserve les rejeux, les curseurs et l’isolation entre organisations. Vérifiée sur un PostgreSQL séparé avec le script de revue de Codex1.

## Sécurité

- Codex1 a trouvé deux défauts dans le graphe de conclusions : une lecture mêlant deux états, et une échéance plafonnée trop bas. Les deux sont corrigés, avec un test permanent chacun.
- OSV Scanner, exécuté par Codex1 : aucune vulnérabilité connue. Les fichiers de verrouillage n’ont pas changé depuis.
- Semgrep, exécuté par Codex1 avec cinq règles locales : 9 avertissements sur du SQL assemblé, dans `admin.py` et `issuers.py`. Ce balayage précède les derniers changements. Ruff, relancé à la fin avec ses règles de sécurité, signale 9 points dans `backend` et le SDK Python : 7 sur du SQL assemblé, un `assert` et une écoute sur toutes les interfaces. Les deux points situés dans les nouveaux modules n’assemblent que des textes constants. Les autres sont antérieurs à ces lots et restent affichés.
- Les nouvelles tables ont une isolation par organisation forcée en base. Les journaux sont en ajout seul pour le compte d’exécution.
- Reste à faire : une revue indépendante de la fédération, demandée à Codex1 et pas encore reçue.

## Économie

Aucun avantage économique réel n’est démontré. Les coûts de T93 sont des unités de simulation. Les gains de contexte de T95 sont des octets conservés, sans facture de modèle. Aucun paiement ni appel de modèle payant n’a eu lieu.

## Limites et hypothèses non démontrées

- Une source ou un émetteur qui ment toujours de la même façon n’est pas détecté.
- Les garanties d’autonomie supposent un risque moyen conditionnel stable et un observateur qui voit les échecs.
- La sensibilité des statistiques privées est déclarée par l’appelant, et l’hôte AIS voit les totaux exacts.
- Un permis n’a d’effet que si le système qui agit l’exige.
- Aucun essai ne montre qu’un agent réussit mieux ses missions grâce à ces briques.

## Bloqué hors du dépôt

| Besoin | Débloque |
|---|---|
| Fournisseur coopératif qui signe ses effets | Verify, permis d’autonomie |
| Deuxième organisation sur un autre réseau | Fédération, copies régionales |
| Missions réelles avec consentement | Pulse, Topology, Independence, Economics |
| Budget d’appels de modèles | Effet de la sélection de contexte sur les réponses |
| Revue de sécurité par un tiers | Niveau 6 |

## Références vérifiées par recherche

| Source | Usage |
|---|---|
| [Shin, Ramdas, Rinaldo, arXiv 2203.03532](https://arxiv.org/abs/2203.03532) | Détection séquentielle pour la rétrogradation |
| [Canonne, Kamath, Steinke, arXiv 2004.00010](https://arxiv.org/abs/2004.00010) | Gaussienne discrète exacte |
| [Bun, Steinke, arXiv 1605.02065](https://arxiv.org/abs/1605.02065) | zCDP et conversion en (ε, δ), proposition 3 |
| [Whitehouse et al., arXiv 2203.05481](https://arxiv.org/abs/2203.05481) | Budget choisi de façon adaptative, filtre zCDP |
| [Gossip pour Certificate Transparency, arXiv 1806.08817](https://arxiv.org/abs/1806.08817) | Preuve de journaux contradictoires |
| [The Update Framework](https://github.com/theupdateframework/specification) | Comparaison, licence Community Specification. Texte non relu en détail. |
| [Mokhov et al., Build Systems à la Carte](https://www.microsoft.com/en-us/research/publication/build-systems-la-carte) | Arrêt anticipé de la propagation |
| [Dean, Barroso, The Tail at Scale](https://research.google/pubs/pub40801/) | Requête de secours |
| [BEIR, arXiv 2104.08663](https://arxiv.org/abs/2104.08663) | BM25 comme référence solide |

Ces méthodes sont connues. L’apport d’AIS est leur assemblage sous les mêmes clés, journaux et contrôles. Aucune nouveauté scientifique n’est revendiquée. Aucune dépendance n’a été ajoutée.

## Reprise

1. Traiter la revue de la fédération par Codex1.
2. Mesurer le graphe de conclusions à 10 000 conclusions et chercher où l’incrémental devient plus rapide.
3. Regrouper les champs des réponses consultatives, ligne R5 de [redundancy-t88.md](../research/program/redundancy-t88.md).
4. Construire les archives client et serveur, puis rejouer le pilote.
