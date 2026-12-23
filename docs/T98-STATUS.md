# État final · 23 décembre 2026 · version locale

T98 ferme le lot de finalisation : file d’attention équitable, somme sécurisée, relecture indépendante de T92 à T98, matrice officielle et paquets locaux. Rien n’est publié, ni commité, ni déployé.

- 22 concepts : [MATRIX.md](MATRIX.md). Capacités : [MATRIX-T97.md](MATRIX-T97.md).
- Guide exécuté par les tests : [correctable-knowledge.md](correctable-knowledge.md).
- Qualification production, qui suit cette livraison : [QUALIFICATION-PRODUCTION.md](QUALIFICATION-PRODUCTION.md).
- Lots précédents : [T97-STATUS.md](T97-STATUS.md).

## Ajouts

| Ajout | Accès | Limite |
|---|---|---|
| Somme sécurisée : l’hôte ne lit que le total bruité | REST, SDK Python complet, ouverture et suivi en TypeScript et MCP | Aucune revue cryptographique externe. Entrées non vérifiées. |
| File équitable, au choix par politique | REST, Python, TypeScript, MCP | Charges simulées |
| `can_execute: false` sur toutes les analyses communes | REST | aucune |
| Mesure demandée, relevée puis validée par deux agents distincts | REST, Python, TypeScript, MCP | Égalité de texte stricte |
| Inventaire authentifié des ressources | REST, Python, TypeScript, MCP | Déclaré par le gestionnaire |
| Point de reprise d’un flux, activité des agents, rejeu par MCP | voir la matrice | voir la matrice |
| Noms d’agents enregistrés à la création de l’espace | REST, Python, TypeScript, MCP | Fixés à la création |
| Signature relative dans Transfer, expérimentale | Python, TypeScript, REST | Aucun avantage démontré |

La participation à une somme sécurisée demande le SDK Python : les clés et les valeurs restent chez le participant.

## File équitable : hypothèses fixées avant l’essai

Résultat brut : [attention-t98.json](../research/program/results/attention-t98.json). Seuils inchangés après lecture.

| Hypothèse | Verdict | Mesure |
|---|---|---|
| H1 strict sert moins de 5 % des demandes de priorité 0, équitable toutes | fausse | 10,8 % et 100 % |
| H2 aucune attente au-delà de la borne démontrée | vraie | 0 dépassement sur 22 069 demandes |
| H3 attente p95 de la priorité 9 au plus doublée | vraie | 0,9 min contre 11,2 min |
| H4 strict livre deux budgets autour d’une limite de fenêtre | fausse | 1,95 budget, contre 1,0 pour équitable |
| H5 isolation face à la charge des autres | fausse | équitable stable. Le critère sur la méthode de comparaison ne comptait pas les demandes perdues : il ne mesurait pas ce qui était voulu. |
| H6 surcoût HTTP d’au plus 10 % | vraie | 9,09 ms contre 9,01 ms |

## Relecture indépendante

Deux agents qui n’avaient pas écrit le code l’ont relu avec leurs propres vérifications. Ce n’est pas une revue de sécurité par un tiers. Leurs tests sont conservés : `tests/independent/test_t98_review.py` et `test_t98_review_sum.py`.

| Défaut | Gravité | État |
|---|---|---|
| Autonomie : des échecs laissés sans réponse permettaient une promotion | bloquant | corrigé, une action sans résultat compte comme un échec |
| Autonomie : les preuves de l’ancien modèle comptaient pour le nouveau | bloquant | corrigé |
| Autonomie : le silence prolongeait la validité des preuves | à corriger | corrigé |
| Autonomie : la clé de l’agent pouvait voir quelles actions sont auditées | à corriger | corrigé |
| Fédération : une rotation de clé cachait deux journaux contradictoires | à corriger | corrigé. L’affirmation de T94 « détecté partout » était fausse dans ce cas. |
| Conclusions : agenda très lent, jusqu’à 10,4 s | à corriger | corrigé, parcours du graphe en une passe |
| Fédération : durée de validité trop longue avant un énoncé futur connu | mineur | corrigé |
| Autonomie : plusieurs échelles pour un même agent additionnent les risques | mineur | documenté dans les hypothèses de la réponse |
| Somme sécurisée : un participant pouvait gâcher un tour, ou le budget des autres | à corriger | corrigé |
| Somme sécurisée : erreur 500 sur un message mal formé | à corriger | corrigé |

Vérifié sans défaut : isolation entre organisations sur les 11 nouvelles tables, comptabilité de confidentialité, égalité entre calcul incrémental et recalcul complet, borne d’attente, impossibilité trouvée d’isoler un vecteur dans la somme sécurisée sous les hypothèses écrites.

## Défauts trouvés lors du gel, corrigés

| Défaut | Correction |
|---|---|
| Quatre routes Sync absentes de `openapi.json` | Fichier régénéré, test vert |
| `resolve` répondait toujours 404 : aucune interface publique n’enregistrait de nom | `agent_names` accepté à la création de l’espace |
| Deux outils MCP de Knowledge visibles pour aucun rôle, donc inutilisables | Rendus visibles, avec un test qui interdit ce cas |
| MCP permettait de lire sa boîte sans l’acquitter, ni rendre une tâche, ni déclarer sa présence | Trois outils ajoutés |

Les trois contrôles de droits PostgreSQL passent : rôle d’exécution, rôle non propriétaire, journal Signal immuable.

## Interfaces des six produits

Nombre d’opérations REST et d’outils MCP d’AIS. Les connecteurs de services tiers n’y figurent pas. « Exécuté » veut dire qu’un test a obtenu un résultat de l’API réelle.

| Produit | REST | REST exécutées | Outils MCP | MCP exécutés |
|---|---|---|---|---|
| Verify | 9 | 9 | 8 | 8 |
| Audit | 75 | 75 | 71 | 71 |
| Transfer | 6 | 6 | 6 | 6 |
| Sync | 33 | 33 | 46 | 46 |
| Independence | 3 | 3 | 3 | 3 |
| Topology | 3 | 3 | 3 | 3 |
| **Six produits** | **129** | **129** | **137** | **137** |
| Comptes, missions, modules historiques | 104 | 101 | 36 | 36 |
| **Total** | **233** | **230** | **173** | **173** |

Sync a plus d’outils que de routes : une même route accepte plusieurs commandes. SDK Python : 209 méthodes, dont 186 exécutées contre l’API réelle ; les autres n’ont qu’un contrôle de route ou aucun. SDK TypeScript : toutes les routes des six produits sont atteintes avec un réseau simulé, et les parcours principaux tournent contre l’API réelle dans la recette d’installation. Détail : [interfaces.json](../research/validation/final/interfaces.json).

## Origine du travail

| Catégorie | Contenu |
|---|---|
| Développé par AIS | Registres, permis, Flow, Preview, Sync, Signal, contrôles d’accès |
| Logiciel libre intégré | PostgreSQL, FastAPI, SQLAlchemy, cryptography, OR-Tools, securesystemslib, OpenTelemetry |
| Méthode publiée, assemblée par AIS | Somme sécurisée, gaussienne discrète, tests séquentiels, file équitable, journaux signés |
| Innovation scientifique originale démontrée | aucune |
| Hypothèse non validée | Interopérabilité latente, concept 22, offerte à titre expérimental |

Aucune dépendance ajoutée dans T98.

## Recette

| Contrôle | Résultat |
|---|---|
| Suite Python complète sur l’état final, PostgreSQL 17 | 1 145 réussites, 0 échec, 1 ignoré sur 1 146 |
| SDK TypeScript | 14 sur 14 |
| Installation neuve et mise à jour T78 → T98, depuis les seuls paquets ZIP | 45 contrôles sur 45 |
| Portail | build réussi et 25 contrôles de bout en bout sur 25, dans une copie extraite de l’archive |
| Exemples de code du portail, REST, Python, TypeScript, MCP | 4 sur 4 contre l’API réelle |
| Vulnérabilités npm connues | 0 |
| Ruff, règles de sécurité | 12 alertes sur le code livré : les 9 déjà décrites dans T97 et 3 appels de commandes fixes dans `start_local.py` |

Test ignoré : `test_profiles`, qui demande un interpréteur v2 isolé. Preuves : [research/validation/final](../research/validation/final).

## Démarrage vérifié depuis les archives extraites

| Chemin | Résultat |
|---|---|
| `start_local.py`, sans Docker, sous Windows | Installe PostgreSQL 17, construit le portail et ouvre le site. Arrêt puis reprise en 3 s, données conservées |
| `docker compose --profile dashboard`, archive portail | Trois conteneurs sains, clé de signature créée, mission acceptée, certificat valide |
| `docker compose`, archive serveur | Image construite. Lancement non rejoué : même Dockerfile que l’archive portail |
| Parcours dans le navigateur | Trois missions d’exemple réelles, inscription, vérification de l’adresse, création d’une clé |

Deux défauts d’installation trouvés et corrigés : l’archive portail ne contenait pas deux fichiers exigés par le Dockerfile, et Compose ne prévoyait pas de clé de signature, donc pas de certificat. Les images n’ont pas été analysées contre les vulnérabilités connues. `start_local.py` n’a pas été essayé sous Linux ni macOS.

## Portail

Nouvel accueil, page Missions, démonstration Verify réelle et page des 22 concepts, livrés par la session chargée du frontend. La somme sécurisée et la file équitable n’ont pas d’écran dédié : on y accède par l’API, les SDK et MCP. Les prix ne sont pas fixés, le site le dit.

## Ouvert, faute de moyens extérieurs

| Besoin | Concerne |
|---|---|
| Revue de sécurité et de cryptographie par un tiers | Niveau 6, somme sécurisée |
| Fournisseur réel qui signe ses effets | Verify, permis d’autonomie |
| Deuxième organisation sur un autre réseau | Fédération, copies régionales |
| Missions et utilisateurs réels | Attention, Economics, Pulse, Topology |
| Compte de paiement réel et décision de prix | Facturation |
| Décision de Soso sur la publication | Dépôt, hébergement |
