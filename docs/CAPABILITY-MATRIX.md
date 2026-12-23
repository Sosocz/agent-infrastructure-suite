# Cartographie de la version de travail

La [matrice des six produits](EXISTING-PRODUCTS.md) relie les interfaces aux moteurs, cas d’usage, tests et limites. La [matrice stratégique](CONCEPTS-22.md) traite les 22 concepts. [Pulse et Recheck](AIS-PULSE.md) documente les nouveaux parcours. Le [référentiel antérieur](../research/AIS-MASTER-INVENTORY.md) conserve les huit modules historiques et le statut des 31 capacités de la nomenclature précédente. Ces ensembles se recouvrent.

## Inventaire vérifiable

Le [rapport JSON](../research/program/inventory.json) recense 131 opérations OpenAPI et 69 outils du serveur MCP du SDK Python. La section single_module_tools donne les noms disponibles par rôle avec un seul module. Les outils et routes communs ne s’additionnent pas entre profils. Les outils de coordination et d’administration externes à ce catalogue ne sont pas inclus.

| Produit | Opérations sous son préfixe | MCP manager | Autres rôles MCP avec ce seul droit | Exercice de bout en bout |
|---|---:|---:|---|---|
| Verify | 9 | 6 | observer 2 | préparation et contrôle de portée |
| Audit | 16 | 13 | observer 2 | campagne, Pulse, plan de réévaluation |
| Transfer | 6 | 5 | reader 2 | validation du manifeste |
| Sync | 7 | 8 | agent 9, reviewer 4, reader 2 | création de l’espace |
| Independence | 2 | 2 | reader 1 | analyse des origines |
| Topology | 3 | 3 | reader 1 | risque sur graphe fixé |

Les essais de passerelle sont dans [test_six_profiles.py](../tests/api/test_six_profiles.py) et [test_v2_profiles.py](../tests/api/test_v2_profiles.py). Les contrôles plus détaillés de Pulse passent par [le SDK et MCP sur l’API réelle en processus](../tests/api/test_pulse_api.py). Les 131 opérations comprennent aussi les comptes, l’exploitation et les chemins historiques.

## Différences avec T73

Les 31 entrées historiques conservent leur état sous state_t73. Huit renvoient à des sources dont les octets ont changé depuis les empreintes enregistrées. Cela concerne Topology, Independence, Error Propagation, Uncertainty, Dependency, Resource Allocation, Budget Optimization et Swarm Verification. La liste inclut des modifications antérieures à T74. Une empreinte différente ne suffit pas à reclasser une capacité.

Le [générateur](../scripts/program_inventory.py) lit les fichiers suivis et non ignorés connus de Git. Il écarte les configurations personnelles de clients, le journal de coordination et son propre résultat. Il relève les empreintes, les définitions Python par analyse syntaxique, les tests, les opérations et les combinaisons de droits. Il ne démontre ni l’accessibilité de chaque symbole ni la validité scientifique des résultats cités. Les configurations ignorées et données privées ne font pas partie de cette sélection.

```powershell
$env:PYTHONPATH="sdk/python;."
python -m scripts.program_inventory
```
