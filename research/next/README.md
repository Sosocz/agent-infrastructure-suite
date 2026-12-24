# Prochaine évolution d'AIS : recherche technique et prototypes

23 décembre 2026. Rien n'est intégré : `backend/`, `apps/` et `sdk/` sont inchangés sur cette branche. Tout est ici, isolé, au statut expérimental.

- **Résultats à jour** : cycle S4, [s4/RESULTATS.md](s4/RESULTATS.md) (critères `s4/PROTOCOLE.md`, preuves `s4/MATHS.md`, licences `s4/SOURCES.md`) ; cycle S3, [s3/RESULTATS.md](s3/RESULTATS.md) ; cycle S2, [s2/RESULTATS.md](s2/RESULTATS.md). Critères : `s3/PROTOCOLE.md`, `s2/PROTOCOLE.md`. Preuves : [s3/MATHS.md](s3/MATHS.md).
- **Format d'échange proposé** : [s3/RECU-DE-PREUVE.md](s3/RECU-DE-PREUVE.md), expérimental.
- **Laboratoire du site** : [LABO-SITE.md](LABO-SITE.md), branche `research/laboratoire-site`.
- **Ce document** est la première étude. Ses sections 1 à 4, 6 et 7 restent valables. Les chiffres de la section 5 décrivent les moteurs 0.1 et ne sont plus ceux des fichiers `results/`.

### Lancer une mesure sur un modèle

Toujours par `harness.py` : échantillon, `preflight`, arrêt anticipé, reprise. Exemple : `s4/collect.py`. Une réponse déjà obtenue n'est jamais redemandée.

### Ajouter un moteur

1. Un dossier `bricks/<nom>` : `engine.py` (JSON en entrée, JSON en sortie), `manifest.json` (contrat 1), `lab.json` (page, contrat `lab: 1`).
2. `python -m pytest test_next.py test_s3.py test_lab.py` : contrat, isolation, exemples exécutés, chiffres retrouvés dans les fichiers de résultats.
3. `python serve.py` : le moteur apparaît dans le laboratoire, sans reconstruire le site. Une page fautive est écartée et signalée, les autres restent.

## 1. Conclusion

Les dépôts étudiés savent exécuter, reprendre, tracer et noter des agents. Aucun ne fournit, dans le code lu, les cinq points suivants :

1. un taux de réussite garanti quand le juge est lui-même faillible ;
2. une règle de promotion valable quand un optimiseur réutilise sans fin le même jeu de tests ;
3. un protocole portable pour un effet externe dont le résultat est inconnu ;
4. la localisation de l'étape fautive avec un risque d'erreur annoncé ;
5. des étiquettes de sécurité vérifiables d'une organisation à l'autre.

Un prototype mesuré existe pour chacun. Deux méritent une suite en premier : **Calibrate** et **Adaptive Gate**, testés sur de vrais essais d'agents.
**Effects** est le plus utile comme spécification. **Labels** dépend d'un observateur externe. **Blame** n'a que des résultats synthétiques.

Les mathématiques employées sont classiques (section 7). La contribution possible est leur assemblage vérifiable et leur exposition aux agents, pas un théorème nouveau.

## 2. Sources lues

Clones superficiels, lus comme des données, jamais exécutés. La lecture a visé les fichiers centraux de chaque sujet, pas l'intégralité des dépôts.
Le nombre de fichiers de tests vient d'un comptage de noms, pas d'une exécution.

| Dépôt | Version, date | Licence | Fichiers de tests |
|---|---|---|---:|
| [openai-agents-python](https://github.com/openai/openai-agents-python) | 14970b2, 23/12 | MIT | 481 |
| [claude-agent-sdk-python](https://github.com/anthropics/claude-agent-sdk-python) | 469aea8, 23/12 | MIT | 67 |
| [MCP, spécification](https://github.com/modelcontextprotocol/modelcontextprotocol) | fb2bcf7, 21/12 | MIT, transition vers Apache-2.0 | |
| [MCP python-sdk](https://github.com/modelcontextprotocol/python-sdk) | 528341b, 23/12 | MIT | 288 |
| [adk-python](https://github.com/google/adk-python) | cf1c01c, 23/12 | Apache-2.0 | 739 |
| [A2A](https://github.com/a2aproject/A2A) | bdd9c9e, 15/12 | Apache-2.0 | |
| [fara, Universal Verifier](https://github.com/microsoft/fara) | a675d6d, 22/07 | MIT | 7 |
| [STATE-Bench](https://github.com/microsoft/STATE-Bench) | 9f947e1, 02/12 | MIT | 12 |
| [agent-framework](https://github.com/microsoft/agent-framework) | 7e23e3f, 21/12 | MIT | 351 |
| [autogen](https://github.com/microsoft/autogen) | 8390985, 12/11, **archivé** | code MIT, docs CC | |
| [langgraph](https://github.com/langchain-ai/langgraph) | 2d0dc8c, 22/12 | MIT | 206 |
| [dspy](https://github.com/stanfordnlp/dspy) | 2c90703, 22/12 | MIT | 152 |
| [crewAI](https://github.com/crewAIInc/crewAI) | c9beff7, 23/12 | MIT | 583 |
| [temporal](https://github.com/temporalio/temporal), [sdk-python](https://github.com/temporalio/sdk-python) | 6f1263a, 93fc762 | MIT | |
| [restate](https://github.com/restatedev/restate) | bd477e3, 23/12 | **BSL 1.1**, lecture seule | |
| [inspect_ai](https://github.com/UKGovernmentBEIS/inspect_ai) | 1a5908e, 22/12 | MIT | 745 |
| [tau2-bench](https://github.com/sierra-research/tau2-bench) | 9daa383, 18/12 | MIT | 227 |
| [ARE, Gaia2](https://github.com/facebookresearch/meta-agents-research-environments) | e51adc1, 11/12 | MIT | |
| [mem0](https://github.com/mem0ai/mem0) | 01e7109, 16/12 | Apache-2.0 | 132 |
| [graphiti](https://github.com/getzep/graphiti) | 2019b92, 21/12 | Apache-2.0 | 120 |
| [letta](https://github.com/letta-ai/letta) | 8816d3a, 18/10 | Apache-2.0, dépôt presque vide, non analysé | |

Aucun code n'a été copié. Seuls des bits de résultats dérivés de tau2-bench sont inclus (`data/tau2-outcomes.json`, attribution et empreinte de chaque source).
Restate ne doit jamais être copié : sa licence limite l'offre d'une plateforme gérée concurrente.

## 3. Ce que montre le code

**Orchestration et reprise**
- LangGraph avance par étapes synchrones (modèle Pregel). Les écritures partielles d'une étape sont conservées, donc seules les tâches non terminées sont relancées. La durabilité par défaut est asynchrone.
- OpenAI Agents SDK sérialise l'état d'une exécution (`run_state.py`, versions de schéma 1.0 à 1.29). Sa documentation écrit qu'une approbation ne garantit pas une exécution unique, et confie à l'application la réconciliation après un crash. Les garde-fous d'entrée s'exécutent en parallèle par défaut.
- Google ADK annonce une reprise « au moins une fois » et demande des outils idempotents (`apps/_configs.py`).
- Temporal et Restate rejouent un journal déterministe. Restate protège chaque partition par une époque de leader. L'effet dans le système distant reste protégé par une clé d'idempotence, à la charge de ce système.
- Agent Framework lie un point de reprise à l'empreinte du graphe. CrewAI garde les états de flux dans SQLite.

**Protocoles**
- MCP 2026-07-28 passe à des serveurs sans état. Le serveur envoie un `requestState` que le client renvoie. Le SDK Python le scelle avec une expiration, un public et un principal. L'extension Tasks exige une création durable avant réponse.
- A2A signe la carte d'un agent (JWS). Les tâches, messages et artefacts n'ont pas de signature. `metadata` et `extensions` permettent d'en ajouter une.

**Sécurité**
- Agent Framework contient une implémentation expérimentale de FIDES (`security.py`) : intégrité, confidentialité, contenu non fiable remplacé par une variable. Les étiquettes vivent dans le processus et ne sont pas signées.
- Claude Agent SDK offre des points d'interception avant et après chaque outil : c'est l'emplacement naturel d'un observateur AIS côté client.

**Vérification et évaluation**
- Universal Verifier sépare processus et résultat, vérifie les captures, cherche les effets non demandés et retient l'instance médiane. Tout repose sur des juges LLM. Aucun intervalle de confiance n'est calculé.
- STATE-Bench combine une différence d'état déterministe et un juge LLM. Il rapporte pass@1 et pass^5 sur 450 tâches.
- ARE compare les événements à un graphe d'événements attendus et contrôle la causalité.
- inspect_ai a la statistique la plus soignée du lot : erreurs groupées, bootstrap, Wilson. Ces intervalles supposent toutefois que la note est juste.
- ADK et tau2 calculent pass^k comme estimation ponctuelle.

**Mémoire et optimisation**
- Graphiti date la validité des faits et garde leurs épisodes d'origine. mem0 conserve un historique de modifications, sans preuve ni validité temporelle.
- DSPy (MIPRO) garde le candidat au meilleur score sur le jeu de validation. Le score du gagnant est donc biaisé vers le haut si on le rapporte tel quel.

## 4. Comparaison avec AIS

| Sujet | AIS possède | Manque ou amélioration |
|---|---|---|
| Reprise, exclusion | Flow Kernel : époques, budget en arbre, continuation typée, vérification de modèle | Effet externe : le noyau compte l'effet, il dit lui-même ne pas juger ce qui s'est passé dehors |
| Effet inconnu | Verify garde `UNKNOWN` et refuse de conclure | Pas de protocole générique proposé aux destinations |
| Statistique | Audit fini exact, essais Pulse gelés, bornes valides à tout instant, Dawid-Skene | Juge faillible plus quelques labels exacts. Suite de candidats non bornée et adaptative |
| Provenance | Certificats DSSE, Independence, Web de conclusions | Étiquettes de flux (origine non fiable, secret) et déclassement signé |
| Causalité | Contrefactuels exacts dans un modèle fini déclaré | Localisation d'une erreur par rejeux aléatoires d'un agent réel |
| Mémoire | Validité, dépendances et révision des conclusions, fédération signée | Rien de prioritaire : AIS est plus strict que mem0 et Graphiti sur la preuve, moins riche sur l'extraction depuis du texte |
| MCP | Serveur principal jusqu'à 2025-11-25 | Version 2026-07-28 présente seulement dans l'évaluation `integrations/mcp_v2`. **Mise à niveau à planifier** |
| A2A | Découverte (`a2a_discovery.py`) | Reçus AIS comme extension d'artefact |
| Exécution d'agents | Volontairement absente | Ne pas refaire un orchestrateur |

## 5. Mesures de la première version (historique)

Versions suivantes : bornes conjointes pour Calibrate, budget de risque récupéré pour Gate, essais de crash réels pour Effects, méthode sans taux déclarés pour Blame.

Reproduction complète en moins de dix secondes, graines fixes. Deux exécutions donnent des fichiers identiques.

```powershell
foreach ($b in "calibrate","gate","effects","blame","labels") { .venv/Scripts/python research/next/bench_$b.py }
```
```powershell
.venv/Scripts/python -m pytest research/next/test_next.py -q
```

### Calibrate, données réelles
26 lots tau2-bench de 200 ou 456 essais. Juge bon marché : « toutes les actions de référence ont été retrouvées ». Vérité : récompense officielle. 60 labels exacts par lot, 400 tirages, cible 95 %.

| Méthode | Couverture moyenne | Pire lot | Lots sous 90 % | Largeur moyenne |
|---|---:|---:|---:|---:|
| Juge seul | 73,1 % | 0 % | 7 | 0,087 |
| Prediction-powered, approximation normale | 73,8 % | 12,8 % | 12 | 0,092 |
| Labels seuls, exact | 96,6 % | 93,5 % | 0 | 0,211 |
| **Calibrate, exact** | 99,9 % | 99,8 % | 0 | 0,186 |

- **Négatif** : Calibrate est plus large que les labels seuls sur 11 lots sur 26, dont tous les lots airline et retail, où le juge se trompe de 23 à 33 %. Il ne sert que si le juge est bon. Le choix entre les deux méthodes doit être fait avant de voir les labels.
- L'échec de l'approximation normale vient surtout des juges presque parfaits : 60 labels sans erreur donnent une variance nulle. Une variante exacte ou bootstrap de cette méthode pourrait faire mieux, elle n'a pas été testée.
- Le juge est un contrôle déterministe, pas un LLM. Un essai avec un juge LLM et des labels humains reste à faire.
- Même données : estimer la réussite de quatre essais sur quatre par p⁴ la sous-estime de 22 points en moyenne. Les tâches n'ont pas la même difficulté, il faut mesurer pass^k directement.

### Adaptive Gate, données réelles puis synthétiques
- **Réel, même agent contre lui-même** : 312 paires. « Le meilleur score gagne » promeut 134 fois à tort, la règle proposée 6 fois (1,9 %, pour un niveau de 2,5 % au premier test). Le meilleur de quatre essais identiques affiche un gain fictif de 3,1 points en moyenne, 8,1 au maximum.
- **Réel, agents différents** : 106 promotions sur 114 paires séparées de plus de 10 points, 0 sur 166 paires inférieures ou égales. La référence utilise les quatre essais, dont celui testé.
- **Synthétique, attaque** : 200 candidats équivalents. Règle gloutonne trompée dans 59 mondes sur 60, règle proposée dans 1 sur 60. Le jeu réutilisé annonce 63,8 % pour une vérité de 50 %.
- **Négatif** : la puissance baisse vite. Avec 100 tâches, un gain de 10 points est vu dans 94 % des cas au premier test et 2 % au dixième. Avec 400 tâches, 97 % encore au centième.

### Effects, vérification exhaustive d'un modèle borné

| Stratégie | Effets maximum | Peut finir « inconnu » |
|---|---:|---|
| Rejouer après crash | 3 (borne du modèle) | non |
| Clé d'idempotence à durée limitée | 3 | non |
| Lire puis rejouer si absent | 3 | non |
| Noter l'intention, arrêter au moindre doute | 1 | **oui** |
| Clé jamais oubliée | 1 | non |
| **Échéance imposée par la destination, puis lecture** | 1 | non |

Lire avant de rejouer ne suffit pas : la première demande peut arriver après la lecture. Le plus court historique fautif est dans `results/effects.json`.
Limite : la destination doit appliquer l'échéance avec sa propre horloge et offrir une lecture à jour. Sans coopération de sa part, il faut choisir entre doublon possible et résultat inconnu.

### Blame, synthétique

| Cas | Bissection simple | Bissection, majorité de 9 | Blame 95 % |
|---|---:|---:|---:|
| 32 étapes, rejeu 90 % / 10 % | 51 %, 5 rejeux | 100 %, 45 | 97 %, 11 |
| 32 étapes, 70 % / 20 % | 24 %, 5 | 75 %, 45 | 96 %, 30 |
| 128 étapes, 70 % / 20 % | 16 %, 7 | 64 %, 63 | 95 %, 40 |

- **Négatif** : si les taux déclarés sont trop optimistes, 32 % d'erreurs au lieu de 5 %. Si l'agent a réparé seul une erreur antérieure, 22 %. Déclarer des taux prudents corrige le premier cas, pas le second.
- Aucun rejeu d'agent réel. Le coût en appels au modèle serait le vrai frein.

### Labels, synthétique

| Étiquettes | Attaques passées sur 2 280 | Actions légitimes bloquées sur 1 720 |
|---|---:|---:|
| Contexte local, perdues entre organisations | 1 244 | 373 |
| Contexte entier, signées | 0 | 849 |
| Lectures réelles, signées | 0 | 0 |

- La dernière ligne est parfaite par construction : la vérité de référence est la même fermeture de graphe. L'essai mesure le coût des deux autres choix et vérifie l'implémentation.
- 133 altérations sur 133 sont refusées. **Négatif** : 19 lectures non déclarées sur 19 passent. Une signature prouve qui parle, pas qu'il dit tout. Il faut un observateur séparé du producteur, comme Verify le demande déjà.

## 6. Architecture d'extension

`host.py` est un prototype exécutable :

```
client → API/MCP AIS (compte, droits, crédits, isolation) → hôte → brique (JSON → JSON) → reçu → signature AIS
                    cœur inchangé                          └── processus séparé, sans base, sans clé, sans réseau requis
```

- Une brique est un dossier : `manifest.json` (entrées, sorties, type de garantie, dépendances, délai) et `engine.py`, fonction pure.
- L'hôte refuse un import non déclaré, un champ inconnu, un dépassement de délai, une sortie incomplète. Il exécute exactement les octets contrôlés et rend un reçu : code, entrée, sortie, version.
- Le type de garantie est affiché tel quel : exact, statistique, exhaustif dans un modèle borné, conditionnel. Aucune note globale.
- **Limite** : un processus séparé n'est pas un bac à sable. Code relu uniquement, conteneur sans réseau avant toute brique tierce.
- Raccordement futur minimal : une route unique dans le cœur, réutilisant le calcul consultatif, la mesure d'usage et la signature existants. Désactivée par défaut, aucune migration pour les briques sans état.

Passage au cœur, dans l'ordre : données réelles hors échantillon, contre-expertise d'un autre agent, comparaison à une méthode publiée, demande d'un utilisateur, puis décision de Soso.

| Brique | Produit possible | Prochaine preuve exigée |
|---|---|---|
| Calibrate | Indépendant, pour toute équipe qui note des IA avec une IA | Juge LLM et labels humains, licence vérifiée |
| Adaptive Gate | Indépendant, compagnon de DSPy et des boucles d'auto-amélioration | Vraie optimisation, jeu de test privé de 400 tâches ou plus |
| Effects | Spécification ouverte et tests de conformité, reçu AIS payant | Une vraie destination de test qui applique l'échéance |
| Labels | Extension A2A et MCP | Observateur séparé qui déclare les lectures |
| Blame | Outil de diagnostic | Rejeux d'un agent réel, budget d'appels à autoriser |

Écarté après recherche : le placement optimal de vérificateurs dans un graphe d'agents. Le sujet est déjà occupé ([Sherlock](https://arxiv.org/abs/2511.00330), [2607.09765](https://arxiv.org/pdf/2607.09765), [2606.27409](https://arxiv.org/abs/2606.27409)).

## 7. État de l'art

Articles repérés par recherche, lus en résumé et non reproduits.

- Juge faillible : [2601.20913](https://arxiv.org/pdf/2601.20913v1) contrôle déjà l'erreur en échantillon fini, [2511.21140](https://arxiv.org/html/2511.21140v3), [2601.05420](https://arxiv.org/html/2601.05420v1). **Calibrate doit être comparé au premier avant toute revendication.**
- Sélection : [2610.09239](https://arxiv.org/pdf/2610.09239) étudie le biais du gagnant dans les boucles d'auto-amélioration. La preuve de la règle suit l'argument connu du comptage des historiques (Dwork et al., Blum et Hardt, 2015).
- Attribution : [Who&When](https://arxiv.org/abs/2505.00212) rapporte 14,2 % de réussite sur l'étape fautive pour sa meilleure méthode. [DeFA](https://arxiv.org/pdf/2610.01256) utilise les dépendances. La recherche binaire bruitée est ancienne (Horstein, 1963).
- Flux d'information : [FIDES](https://arxiv.org/abs/2505.23643), [limites](https://arxiv.org/pdf/2611.10395). Le propriétaire qui autorise le déclassement vient de Myers et Liskov (1997).
