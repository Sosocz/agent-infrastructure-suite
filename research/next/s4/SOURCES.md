# Sources externes utilisées en S4

| Source | Licence vérifiée | Usage | Statut |
|---|---|---|---|
| [Terminal-Bench 2.0 trajectories](https://huggingface.co/datasets/yoonholee/terminalbench-trajectories) | Apache-2.0, fiche du jeu | Réussite et coût par essai. Traces non téléchargées | Mesures de tiers, analyse AIS |
| [Banking77](https://huggingface.co/datasets/PolyAI/banking77) | CC-BY-4.0 | Textes réels, codes remplacés | Attribution requise |
| [CLINC150](https://huggingface.co/datasets/clinc/clinc_oos) | CC-BY-3.0 | Textes réels, codes remplacés | Attribution requise |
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

## Antériorités lues avant de construire

- Redémarrage d'agents : [ReD](https://arxiv.org/abs/2601.21522), [Continue or Restart](https://arxiv.org/abs/2610.35971), [Fail-Fast](https://arxiv.org/abs/2608.03222). Déjà couvert : pas de moteur AIS.
- Nombre de reproduction des hallucinations : [2606.07941](https://arxiv.org/abs/2606.07941). Seuil de correction retardée : [2606.27409](https://arxiv.org/abs/2606.27409). Déjà couvert entre agents.
- Expérience compilée en règles : [2605.14237](https://arxiv.org/abs/2605.14237), [Compiled Memory](https://arxiv.org/abs/2603.15666), [AgentRR](https://arxiv.org/abs/2505.17716). Déjà couvert : simple pièce de la chaîne.
- Plan factoriel sur les pièces d'un agent : [2605.05716](https://arxiv.org/abs/2605.05716). La configuration la plus simple y suffit souvent.
- Mémoire dégradée par ses propres écritures : [2605.12978](https://arxiv.org/abs/2605.12978), [Memory Contagion](https://arxiv.org/abs/2606.23195).
- Invalidation par dépendances : [PACMI](https://arxiv.org/abs/2610.05732). Tests groupés bruités : [Cuturi et al. 2020](https://arxiv.org/abs/2004.12508), sans lien avec la mémoire d'agents.
- Transfert de mémoire entre modèles : [MemCollab](https://arxiv.org/abs/2603.23234), souvent nuisible quand elle est recopiée telle quelle.

Résumés et extraits lus, pas toujours le texte entier. Une absence dans cette liste ne prouve pas la nouveauté.
