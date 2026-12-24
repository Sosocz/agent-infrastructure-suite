# S6, premier passage : cinq petits tests hors de la mémoire

24 décembre 2026. Critères écrits avant mesure dans [PROTOCOLE.md](PROTOCOLE.md). Directions et suites : [CARTE.md](CARTE.md). Tout est exploratoire sauf mention contraire.

| Test | Question | Résultat | Catégorie |
|---|---|---|---|
| F | 20 tâches choisies valent-elles 40 au hasard ? | **Non.** Erreur −20 % pour 30 % annoncés | 1, à réutiliser quand même |
| J | Savoir si un agent atteint un seuil, avec moins de tâches | **Oui.** 54 tâches au lieu de 89, 71 au hasard, verdict toujours exact | 1, ajouté à `settle` |
| G | Un même outil pour Claude, GPT et Gemini | **Oui, au troisième moteur.** 489 schémas jamais vus, 29 340 valeurs : 0 erreur hors deux cas annoncés par le moteur (55 valeurs) | 2, moteur `portable` |
| D | Un petit modèle découvre-t-il mieux que le hasard ? | **Non.** 2 000 propositions, 0 amélioration ; le hasard améliore 3 fois sur 5 | 1, avec un bras aveugle obligatoire |
| I | Un serveur applique-t-il ce qu'il accepte ? | **Non.** 8 réglages sur 25 rompus sans un mot, dont 4 promis | 2, étendu par K |
| K | Ce défaut est-il propre à un serveur ? | **Non, mais pas général.** Promesses rompues en silence : llama.cpp 4, Ollama 8, vLLM 0. Il change aussi avec le modèle, sur le même serveur | 2, moteur `promises` |
| L | `promises` crie-t-il au loup sur de vrais échanges ? | **Non sur les demandes entières** (0 sur 5 038), **oui sur des traces partielles** (2,0 pour mille, seuil 1) : L1 manquée | 2 |

## Ce qui relie G et I

Une erreur visible se corrige. Une règle acceptée puis ignorée passe en production. C'est le fil le plus prometteur trouvé hors de la mémoire : dire, pour chaque IA et chaque serveur, ce qui est vraiment appliqué, et vérifier soi-même le reste. Aucune recherche exhaustive d'antériorité n'a encore été faite sur ce point : rien n'est revendiqué.

## Test K : lire la réponse, pas le code 200

- **Deux outils libres proches** : [am-i-openai-compatible](https://github.com/heiervang-technologies/am-i-openai-compatible) (MIT) tient un tableau par serveur, [llm-comply](https://github.com/Oaklight/llm-comply) (MIT) vérifie la forme des réponses. À réutiliser pour cela. LiteLLM signale ce qu'il retire lui-même, pas ce que le serveur ignore.
- **Ce qui manque, d'après une recherche courte** : comparer chaque réponse à sa demande, pendant l'usage. Le même serveur respecte un outil imposé avec Granite et l'ignore avec Gemma : un tableau par serveur ne le dit pas.
- **`promises`** : une demande, sa réponse, la liste des promesses rompues. Sans modèle, sans réseau, quel que soit le serveur. Il dit aussi ce qu'une seule réponse ne peut pas montrer (température, graine).
- **Leçon** : deux contrôles écrits par la même main se trompent ensemble. Ils accusaient vLLM à tort sur une date ; seule la norme a tranché.

## Échecs gardés

- F1, F2, D1, D2, K1 : manquées. K1 annonçait au moins trois promesses rompues sur chaque serveur ; vLLM n'en rompt aucune.
- `portable` : G3 manquée au premier passage, G4 manquée sur les outils de GitHub (39 valeurs perdues), G5b manquée sur des schémas généraux (283 valeurs perdues, 2 plantages). Chaque correction a été rejouée sur un jeu encore fermé. G6 est la seule confirmation.

## Limites

Règles des trois fournisseurs lues dans leurs documentations du 24 décembre 2026, aucun appel payant. Test I : un serveur, une version, un modèle. Test K : trois serveurs, une version chacun ; vLLM en version processeur avec un modèle bien plus petit ; réponses sans flux ; 8 demandes par réglage, une rupture rare échappe. Test D : un petit modèle, un problème simulé. Tests F et J : un seul banc d'essai. Le cœur d'AIS et le pilote sont inchangés.

## Test L : `promises` sur de vrais échanges d'agents

Critères écrits avant mesure, deux jeux fermés ouverts après gel du moteur. Moteur revu entre-temps par Codex2, qui a écrit son propre juge à partir des normes : cinq désaccords, tous à nous, corrigés avant ouverture.

- **Sur des captures de demandes entières** (hf-hub et transformers-coding, 16 598 réponses lues) : 13 alarmes, toutes justes (GLM-4.6 par le routeur Hugging Face rend jusqu'à 11 037 jetons pour une limite de 4 096). Aucune fausse alarme : borne haute 0,76 pour mille sur le jeu fermé.
- **Sur des traces OpenTelemetry** (Exgentic, 216 918 réponses, cinq grands modèles) : 506 alarmes, 389 fausses à coup sûr, car la trace ne garde qu'une partie des outils proposés. **L1 manquée** : 2,0 pour mille, seuil 1.
- **Vraies ruptures** : 62 appels d'outils que l'environnement ne connaît pas, chez Claude, Gemini, Kimi et DeepSeek.
- Flux identiques à ceux d'OpenAI : 5 027 sur 5 027. Fautes ajoutées : 151 899 trouvées sur 151 899. Arguments jugés comme `jsonschema` : 163 977 sur 163 977.
- Ce que les agents envoient vraiment : presque rien à vérifier en dehors des outils. Aucun `strict`, aucun `n`, aucun `response_format` dans les 248 113 réponses.
