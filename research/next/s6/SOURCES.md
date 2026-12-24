# Sources de S5 et S6 : licences des données, du code et des poids, séparément

Relevé du 24 décembre 2026, dans les dépôts eux-mêmes.

| Élément | Nature | Licence | Usage ici |
|---|---|---|---|
| [LEDGAR, dans LexGLUE](https://huggingface.co/datasets/coastalcph/lex_glue) | Données | CC-BY-4.0 | S5. 64 types, 90 clauses de 400 caractères au plus chacun, dans `../data/ledgar.json` |
| [all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) | Poids | Apache-2.0 | S5. Déjà présent sur ce PC. Poids non copiés dans le dépôt |
| [Terminal-Bench 2.0](https://github.com/harbor-framework/terminal-bench-2), scores publics | Données | Apache-2.0 | Test F, déjà utilisé en S4 |
| [Serveur MCP de GitHub](https://github.com/github/github-mcp-server), commit abadc771 | Schémas d'outils | MIT | G4. 159 schémas dans `../data/github-mcp-tools.json`, mention de droits conservée |
| [JSONSchemaBench](https://huggingface.co/datasets/epfl-dlab/JSONSchemaBench), révision 5bd0f464 | Données | MIT sur la fiche | G5, G6. Fichiers non copiés dans le dépôt. Les schémas viennent de dépôts tiers : raison de ne publier que les totaux |
| [Vérificateur hors ligne d'OpenAI](https://github.com/openai/openai-python/tree/main/examples), commit 222b5549 | Code | Apache-2.0 | Juge extérieur. Fonction utilisée lue ligne à ligne ; ni réseau, ni processus, ni accès disque hors son fichier de règles ; non copié |
| [jsonschema](https://github.com/python-jsonschema/jsonschema) | Code | MIT | Juge extérieur, dans l'environnement jetable des mesures |
| [Gemma 4 E4B](https://huggingface.co/google/gemma-4-E4B-it) et [Granite 4.2 8B](https://huggingface.co/ibm-granite) | Poids | Apache-2.0 | Instruments de mesure, déjà présents |
| [llama.cpp](https://github.com/ggml-org/llama.cpp) | Code | MIT | Serveur local |
| [Ollama](https://github.com/ollama/ollama) 0.40.25 | Code | MIT | Test K. Déjà installé, instance séparée |
| [vLLM](https://github.com/vllm-project/vllm) 0.35.0, version processeur | Code | Apache-2.0 | Test K. Dossier isolé sous Linux, hors dépôt |
| [Qwen3-0.6B](https://huggingface.co/Qwen/Qwen3-0.6B), révision c1899de2 | Poids | Apache-2.0 | Test K, avec vLLM. Poids non copiés dans le dépôt |

Aucun de ces éléments n'entre dans le cœur d'AIS. Aucune API payante appelée : les règles des trois fournisseurs sont lues dans leurs documentations, pas essayées chez eux.
Composants repérés mais non utilisés : voir `CARTE.md`.

| [hf-hub-session-captures](https://huggingface.co/datasets/dacorvo/hf-hub-session-captures), révision 86fdbab8 | Données | Apache-2.0 | Test L, mise au point. Hors dépôt |
| [transformers-coding-session-captures](https://huggingface.co/datasets/dacorvo/transformers-coding-session-captures), révision ebf80ae3 | Données | Apache-2.0 | Test L, jeu fermé, 12 fichiers de 45 Mo au plus. Hors dépôt |
| [agentcap](https://github.com/huggingface/agentcap) | Code | Apache-2.0 | Outil qui a produit les deux jeux précédents. Lu, non exécuté |
| [Exgentic agent-llm-traces-v2](https://huggingface.co/datasets/Exgentic/agent-llm-traces-v2), révision a6662312 | Données | CDLA-Permissive-2.0 | Test L, jeu fermé, 9 fichiers. Hors dépôt, seuls des comptes sont gardés |
| [openai-python](https://github.com/openai/openai-python) | Code | Apache-2.0 | Juge extérieur des flux. Environnement isolé, hors cœur |
| [jsonschema](https://github.com/python-jsonschema/jsonschema) | Code | MIT | Juge extérieur des arguments. Hors cœur |
| [DuckDB](https://github.com/duckdb/duckdb) | Code | MIT | Lecture des fichiers Parquet. Hors cœur |
