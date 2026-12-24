# Sources externes utilisées en S4

| Source | Licence vérifiée | Usage | Statut |
|---|---|---|---|
| [Terminal-Bench 2.0 trajectories](https://huggingface.co/datasets/yoonholee/terminalbench-trajectories) | Apache-2.0, fiche du jeu | Réussite et coût par essai. Traces non téléchargées | Mesures de tiers, analyse AIS |
| [Banking77](https://huggingface.co/datasets/PolyAI/banking77) | CC-BY-4.0 | Textes réels, codes remplacés | Attribution requise |
| [CLINC150](https://huggingface.co/datasets/clinc/clinc_oos) | CC-BY-3.0 | Textes réels, codes remplacés | Attribution requise |
| [MASSIVE, anglais](https://huggingface.co/datasets/AmazonScience/massive) | CC-BY-4.0 (données), copie [mteb](https://huggingface.co/datasets/mteb/amazon_massive_intent) sous Apache-2.0 | Confirmation de U1 et U2 | Attribution requise |
| [Exgentic agent-llm-traces](https://huggingface.co/datasets/Exgentic/agent-llm-traces) | CDLA-Permissive-2.0 | 38 052 appels de Claude, GPT, Gemini, Kimi, DeepSeek : tailles, états, durées. 3 Mo lus sur 984, aucun message | Mesures de tiers, analyse AIS |
| [GSM8K](https://huggingface.co/datasets/openai/gsm8k) | MIT | R1, 200 problèmes du jeu de test | Public depuis 2021 : contamination probable, la même pour les deux bras |
| [CRUXEval](https://huggingface.co/datasets/cruxeval-org/cruxeval) | MIT (données et code) | R1, essai arrêté par la préqualification | Aucun résultat tiré |
| [Granite 4.2 8B](https://huggingface.co/ibm-granite/granite-4.2-8b-GGUF) | Apache-2.0 | Instrument de mesure | Non redistribué |
| [Gemma 4 E4B](https://huggingface.co/google/gemma-4-E4B-it-qat-q4_0-gguf) | Apache-2.0 | Instrument de mesure | Non redistribué |
| scikit-learn, SciPy, NumPy, River | BSD-3 | Bancs d'essai, hors moteurs | Environnement isolé, `requirements.txt` |
| DuckDB | MIT | Lecture partielle des jeux distants | Idem |

## Écartés

| Source | Raison |
|---|---|
| RouterBench | Fichiers pickle : leur lecture peut exécuter du code. Licence absente de la fiche du jeu |
| EmbedLLM | 2,7 Go pour un besoin déjà couvert |
| SWE-bench experiments | Pas de licence déclarée |
| Modèles Liquid AI et Nemotron | Licence « other », non confirmée pour un usage commercial |

## Traces de modèles propriétaires : données, code et poids vérifiés à part (24 décembre)

| Jeu | Modèles | Données | Décision |
|---|---|---|---|
| Terminal-Bench 2.0 | 84 couples agent et modèle GPT, Claude ou Gemini, 89 tâches, cinq essais en général | Apache-2.0 | Utilisé |
| Exgentic | Claude Opus 4.5, Gemini 3 Pro, GPT-5.2, GPT-4.1 | CDLA-Permissive-2.0 | Utilisé, tailles seulement |
| [Toolathlon](https://huggingface.co/datasets/hkust-nlp/Toolathlon-Trajectories) | Claude 4, GPT, Gemini | CC-BY-4.0, accès sur demande de compte | Non ouvert : accepter des conditions revient à Soso |
| [Toolathlon vérifié](https://huggingface.co/datasets/hkust-nlp/Toolathlon-Verified_Trajectories) | idem | Aucune licence déclarée, accès sur demande | Écarté |
| [TRAIL](https://huggingface.co/datasets/PatronusAI/TRAIL) | Erreurs annotées | MIT, accès sur demande | Non ouvert, même raison |
| [multi_challenge](https://huggingface.co/datasets/AgentSuite/multi_challenge-trajectories) | 30 modèles | Aucune licence déclarée | Écarté |
| [PreTrainBench](https://huggingface.co/datasets/PreTrainBench/traces) | Claude, GPT, Kimi | Aucune licence déclarée | Écarté |
| [HAL](https://huggingface.co/datasets/agent-evals/hal_traces) | Claude, GPT, autres | Aucune licence déclarée, 113 Go | Écarté |
| [LiveBench, notes](https://huggingface.co/datasets/livebench/model_judgment) | Nombreux | Aucune licence sur la fiche | Écarté |

Les poids de GPT, Claude et Gemini ne sont pas publiés : seules leurs sorties le sont. La licence d'un jeu ne lève pas les conditions d'usage de chaque fournisseur, qui peuvent interdire d'entraîner un modèle concurrent sur ces sorties. AIS n'entraîne rien dessus. Aucun code de ces dépôts n'est repris ; leur licence de code n'a pas été examinée.

## Antériorités lues avant de construire

- Redémarrage d'agents : [ReD](https://arxiv.org/abs/2601.21522), [Continue or Restart](https://arxiv.org/abs/2610.35971), [Fail-Fast](https://arxiv.org/abs/2608.03222). Déjà couvert : pas de moteur AIS.
- Nombre de reproduction des hallucinations : [2606.07941](https://arxiv.org/abs/2606.07941). Seuil de correction retardée : [2606.27409](https://arxiv.org/abs/2606.27409). Déjà couvert entre agents.
- Expérience compilée en règles : [2605.14237](https://arxiv.org/abs/2605.14237), [Compiled Memory](https://arxiv.org/abs/2603.15666), [AgentRR](https://arxiv.org/abs/2505.17716). Déjà couvert : simple pièce de la chaîne.
- Plan factoriel sur les pièces d'un agent : [2605.05716](https://arxiv.org/abs/2605.05716). La configuration la plus simple y suffit souvent.
- Mémoire dégradée par ses propres écritures : [2605.12978](https://arxiv.org/abs/2605.12978), [Memory Contagion](https://arxiv.org/abs/2606.23195).
- Invalidation par dépendances : [PACMI](https://arxiv.org/abs/2610.05732). Tests groupés bruités : [Cuturi et al. 2020](https://arxiv.org/abs/2004.12508), sans lien avec la mémoire d'agents.
- Transfert de mémoire entre modèles : [MemCollab](https://arxiv.org/abs/2603.23234), souvent nuisible quand elle est recopiée telle quelle.

- Quels souvenirs garder et vérifier : [maintien de la vérité, Doyle 1979](https://doi.org/10.1016/0004-3702(79)90008-0), [ATMS, de Kleer 1986](https://doi.org/10.1016/0004-3702(86)90080-9), [révision des croyances, 1985](https://doi.org/10.2307/2274239), [bandits agités, Whittle 1988](https://doi.org/10.2307/3214163), [apprentissage actif sur flux, 2014](https://doi.org/10.1109/TNNLS.2012.2236570), [IB3, Aha 1991](https://doi.org/10.1007/BF00153759). Pour les agents : [gestion de mémoire, 2505.16067](https://arxiv.org/abs/2505.16067), [MemGuard](https://arxiv.org/abs/2608.21867), [ConsistencyGate](https://arxiv.org/abs/2607.22962), [MemSurgeon](https://arxiv.org/abs/2612.13381), [croyances et provenance, 2606.22030](https://arxiv.org/abs/2606.22030), [budget de vérification, 2608.25553](https://arxiv.org/abs/2608.25553), [erreurs communes aux vérificateurs, 2609.10969](https://arxiv.org/abs/2609.10969). La règle qui gagne ici (ne garder que le vérifié, demander d'abord les cas douteux) est connue. Apport : la mesure, pas la méthode.
- Tests groupés dont le bruit dépend de la taille : [1803.06105](https://arxiv.org/abs/1803.06105), [vue d'ensemble, 1902.06002](https://arxiv.org/abs/1902.06002).
- Vérifier ou raisonner à la demande : [2605.22873](https://arxiv.org/abs/2605.22873), [ODAR, 2602.23681](https://arxiv.org/abs/2602.23681), [2612.02027](https://arxiv.org/abs/2612.02027).
- Qualifier une évaluation : [Inspect AI](https://github.com/UKGovernmentBEIS/inspect_ai) (MIT) et [lm-evaluation-harness](https://github.com/EleutherAI/lm-evaluation-harness) (MIT) lancent, enregistrent et reprennent. Nous n'y avons pas trouvé d'arrêt sur échantillon ; recherche non exhaustive.

Résumés et extraits lus, pas toujours le texte entier. Une absence dans cette liste ne prouve pas la nouveauté.
