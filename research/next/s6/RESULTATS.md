# S6, premier passage : cinq petits tests hors de la mémoire

24 décembre 2026. Critères écrits avant mesure dans [PROTOCOLE.md](PROTOCOLE.md). Directions et suites : [CARTE.md](CARTE.md). Tout est exploratoire sauf mention contraire.

| Test | Question | Résultat | Catégorie |
|---|---|---|---|
| F | 20 tâches choisies valent-elles 40 au hasard ? | **Non.** Erreur −20 % pour 30 % annoncés | 1, à réutiliser quand même |
| J | Savoir si un agent atteint un seuil, avec moins de tâches | **Oui.** 54 tâches au lieu de 89, 71 au hasard, verdict toujours exact | 1, ajouté à `settle` |
| G | Un même outil pour Claude, GPT et Gemini | **Oui, au troisième moteur.** 489 schémas jamais vus, 29 340 valeurs : 0 erreur hors deux cas annoncés par le moteur (55 valeurs) | 2, moteur `portable` |
| D | Un petit modèle découvre-t-il mieux que le hasard ? | **Non.** 2 000 propositions, 0 amélioration ; le hasard améliore 3 fois sur 5 | 1, avec un bras aveugle obligatoire |
| I | Un serveur applique-t-il ce qu'il accepte ? | **Non.** 8 réglages sur 25 rompus sans un mot, dont 4 promis | 2, à étendre |

## Ce qui relie G et I

Une erreur visible se corrige. Une règle acceptée puis ignorée passe en production. C'est le fil le plus prometteur trouvé hors de la mémoire : dire, pour chaque IA et chaque serveur, ce qui est vraiment appliqué, et vérifier soi-même le reste. Aucune recherche exhaustive d'antériorité n'a encore été faite sur ce point : rien n'est revendiqué.

## Échecs gardés

- F1, F2, D1, D2 : manquées.
- `portable` : G3 manquée au premier passage, G4 manquée sur les outils de GitHub (39 valeurs perdues), G5b manquée sur des schémas généraux (283 valeurs perdues, 2 plantages). Chaque correction a été rejouée sur un jeu encore fermé. G6 est la seule confirmation.

## Limites

Règles des trois fournisseurs lues dans leurs documentations du 24 décembre 2026, aucun appel payant. Test I : un serveur, une version, un modèle. Test D : un petit modèle, un problème simulé. Tests F et J : un seul banc d'essai. Le cœur d'AIS et le pilote sont inchangés.
