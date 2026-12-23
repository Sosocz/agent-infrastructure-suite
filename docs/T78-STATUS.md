# T78 — consolidation locale (20/12/2026, Claude)

Recette **locale**, pas une validation en production. Aucun commit, push, déploiement ni dépense.
Supervisor en pause. Frontend non modifié.

| Contrôle | Résultat |
|---|---|
| Doublon de routeur Flow | corrigé : la fixture de `tests/api/test_flow_api.py` ajoutait le routeur déjà inclus par `backend/main.py` (FastAPI `_IncludedRouter` sans `path`, donc détection ratée et routes doublées) |
| Interfaces Flow | REST `/v1/sync/flows`, SDK Python, MCP (`ais_sync_flow_create/op/tree`, description complétée avec `renew`/`reclaim`), TypeScript (union typée 10 opérations, Codex1), manifeste source |
| OpenAPI | régénéré : `Renew`, `Reclaim`, `Spawn.lease_us`, `Spawn.standby`, union `oneOf` 8 → 10 ; `docs/api-reference.md` inchangé |
| Autorisations Flow | acteur = clé authentifiée ; création et opérations manager/agent ; lecture manager/agent/reader ; détenteurs, héritiers et suppléants = clés vivantes du même tenant avec le module Sync ; isolation inter-organisations (tests PG) |
| Recette complète | **866/866**, 317 s (`.local/releases/t78/junit-t78.xml`) |
| Test instable signalé par Codex1 | `test_runtime_grants_and_booking` : 1 échec de sous-processus dans la recette C1, vert 5/5 en isolé et vert dans la recette complète Claude ; cause non identifiée, à surveiller |
| Distributions | construites deux fois, identiques octet pour octet : client `7b295eed…3450`, serveur `89f89f2b…ef0db` |
| Pilote ZIP-only | **34/34** : installation neuve T78 et montée de version depuis les ZIP T77 conservés |
| T77 | `.local/releases/t77` vérifié (`sha256sum -c` OK), non modifié |

Version conservée : `.local/releases/t78/` (ZIP en lecture seule, `SHA256SUMS.release`, JUnit, pilote).

Limites connues de T78 :
- Flow : un arbre = une ligne, opérations sérialisées par arbre (72–121 op/s mesurés), journal
  d'effets plafonné à 4 096. Traité en T79 (Flow v2, une ligne par flux).
- `docs/flow-kernel.md` (français) n'est pas dans les ZIP : les guides livrés sont en anglais.
- Attention : pas de garantie d'absence de famine (documenté par Codex1).

Reproduire :

```
. .local/t75/env.sh
.local/claude-venv/Scripts/python -m pytest -p no:cacheprovider -q
DATABASE_URL=$TEST_DATABASE_URL python -m scripts.distribution <dossier>   # deux fois, comparer
python scripts/t75_pilot.py --work <neuf> --server <zip> --client <zip> \
  --t74-server .local/releases/t77/ais-v6-server.zip --t74-client .local/releases/t77/ais-v6-client.zip
```
