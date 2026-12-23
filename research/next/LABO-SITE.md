# Laboratoire de fiabilité du site AIS : conception

Étude seulement. Aucun fichier de `apps/dashboard` n'est modifié. À reprendre quand le gel du frontend est levé.

## Principe

Chaque élément affiché porte une étiquette visible : **réel**, **synthétique**, **modèle exhaustif** ou **exemple**. Chaque chiffre renvoie au fichier de résultats, à la graine, à la commande et à l'empreinte du code. Un résultat négatif occupe la même place qu'un résultat positif.

## Écrans

| Route proposée | Contenu | Source disponible aujourd'hui | Manque |
|---|---|---|---|
| `/lab` | Entrée et étiquettes de preuve | Résultats de `research/next/results` | Page |
| `/lab/effects` | L'utilisateur choisit une stratégie et avance pas à pas jusqu'au doublon | `effects.json`, historique le plus court | Lecteur d'étapes |
| `/lab/judge` | Curseurs : erreurs du juge, nombre de labels. Intervalles des quatre méthodes | `calibrate.json`, 26 lots réels | Calcul par l'hôte ou table précalculée |
| `/lab/selection` | Deux agents identiques, montrer le gain fictif | `adaptive_gate.json` | Animation |
| `/lab/propagation` | Graphe : cliquer une source fausse, voir les conclusions à revoir | Moteurs Independence, Preview et Web de conclusions | Vue de graphe |
| `/lab/coordination` | Baux, files et transferts d'un espace Sync dans le temps | Routes Sync, compte de l'utilisateur seulement | Chronologie |
| `/lab/compare` | Même protocole, plusieurs méthodes, protocole affiché avant les résultats | Tous les bancs | Tableau commun |
| `/verify` (existe) | Déposer un certificat, vérifier la signature, lire portée et limites | Vérificateur existant | Lien partageable, voir ci-dessous |
| `/docs/maths` | Hypothèses, énoncé, preuve, contre-exemple, code et test de chaque garantie | `research/mathematics`, `research/proofs` | Relecture, rendu des formules |

## Choix techniques

- **Graphes** : SVG rendu par React jusqu'à environ 200 nœuds, disposition calculée côté serveur, liste accessible équivalente au clavier. Pas de nouvelle bibliothèque avant qu'une mesure la justifie.
- **Démonstrations publiques** : résultats précalculés et figés. Aucun calcul anonyme coûteux. Le calcul libre passe par un compte, avec quota et crédits.
- **Certificats consultables** : vérification dans le navigateur. Un lien public est un choix explicite du propriétaire, révocable, et montre seulement empreintes, portée, date et état actuel. Jamais le contenu de la mission.
- **Formules** : MathML natif, sans dépendance. Texte alternatif obligatoire.
- **Reproduction** : bouton « Refaire » qui donne la commande et l'empreinte attendue.

## Ordre conseillé

1. `/lab/effects` : exact, compréhensible, aucun serveur requis.
2. `/lab/judge` : données réelles, ouvre le besoin de Calibrate.
3. `/lab/propagation` : relie le laboratoire aux produits existants.
4. Documentation mathématique, puis coordination et comparaisons.

## Critères d'acceptation

- Aucun chiffre écrit à la main dans une page : lecture du fichier de résultats, test qui compare les deux.
- Accessibilité WCAG AA, 390 à 1 440 px, clair et sombre, animation désactivable.
- Le visiteur peut dire, sans lire la documentation, si un résultat est réel ou simulé.
