# T77 — accélération des 22 concepts (recette locale, 20 décembre 2026)

Il s'agit d'une recette locale. Elle ne vaut **pas** validation en production. Il n'y a eu ni
commit, ni push, ni déploiement, ni publication, ni dépense. Le frontend n'a pas été modifié.
Supervisor reste en pause. T76 est conservé à l'identique dans `.local/releases/t76/` : ZIP en
lecture seule, SHA256SUMS, JUnit, matrice et pilote.

## Organisation

Les 12 tâches T77 ont été créées et attribuées via AIS Agent Sync :

| Tâches | Agent |
|---|---|
| T77-PULSE, T77-POOL, T77-INTEG | Claude |
| T77-C1-PROTO, T77-C1-NEW, T77-C1-CAP | Codex1 |
| T77-C2-PROTO, T77-C2-22, T77-C2-CAP | Codex2 |
| T77-C3-PROTO, T77-C3-NEW, T77-C3-CAP | Codex3 |

Chaque contrat a été relu par un autre agent. Les défauts trouvés en relecture ont été corrigés
avant la recette (voir plus bas).

## Résultats de la recette

| Contrôle | Résultat |
|---|---|
| Suite complète PostgreSQL 17 (cluster dédié) | **844/844**, 0 échec, 0 ignoré, 172 s (`.local/t75/t77-b.xml`) |
| SDK TypeScript | 11/11 (parité dynamique : 0 route manquante) |
| Ruff `backend sdk tests scripts infrastructure` | vert (16 avertissements préexistants dans `research/`, hors périmètre) |
| Distributions construites deux fois | identiques ; client `1de7cf3c…1590`, serveur `cdd16e95…a5249` |
| Pilote T76 → T77 hors dépôt, schéma 0010 → 0011 | **34/34**, aucun blocage ; installation neuve et montée de version depuis les ZIP T76 conservés (`.local/releases/t77/pilot`) |
| Graphify | 4 841 nœuds, 13 345 liens |

Version conservée : `.local/releases/t77/` (ZIP en lecture seule, SHA256SUMS, JUnit, pilote).
Les ZIP ont été construits avant la rédaction de cette note et de `pulse-trials.md`. Une
reconstruction inclurait donc ces deux documents et changerait les empreintes : les octets
testés sont ceux de `.local/releases/t77`.

## Livré en T77 (preuves exécutées)

| Élément | Agent | Contrat | Preuves | Statut proposé |
|---|---|---|---|---|
| Pulse : essais prospectifs | Claude | `POST/GET /audit/pulse/trials…` | Oracle rationnel exact ; tests PG anti-sélection ; 2 relectures Codex2 intégrées | livré localement |
| Pulse : mutualisation inter-organisations | Claude | `…/pool`, `…/pool/revoke` | Migration 0011 ; RLS de consentement mutuel ; 4 organisations en PG ; revue de concurrence Codex3 intégrée | livré localement |
| 04 Preview | C1 | `/audit/preview` | Reçus SDK = MCP ; banc C2 sur 12 graphes, sorties identiques | prototype → livré localement |
| 06 Contrat d'observation (VoI) | C2 | `/audit/observation-plan` | 540 variantes contre l'oracle V4, 0 écart | prototype → livré localement |
| 10/11 Calcul partagé typé | C2 | `/audit/computation` | 100 + 500 DAG contre oracle ; paquet rejoué exact ; **aucun gain CPU** (CSE plus lente que la mémoïsation) ; paquet plus petit | partiel (formel, local) |
| 12 Connaissances privées | C3 | adaptateur `integrations/verify/private.py` | 12 tests PG | partiel (hôte de confiance, bit divulgué volontairement) |
| 15 CDN de preuves | C3 | `/audit/cache` | 9 tests PG, dont redémarrage HTTP | partiel (local au tenant, sans réplication) |
| 07 Catalogue de sources | C3 | `/knowledge/catalog` | 4 tests PG | partiel (local au tenant) |
| 08 Demandes d'observation | C3 | `/sync/observations` | 4 tests PG, rollback sur panne injectée | partiel (résultat non vérifié tant qu'il n'est pas relu) |
| 13 Résolution d'agents | C1 | `/sync/{ws}/resolve/{name}` | Test PG de révocation immédiate | partiel (workspace seulement, pas inter-domaines) |
| 18 Cycle de vie | C1 | `/sync/lifecycle` | Tests PG contre les réservations réelles | partiel (présence déclarée, pas de connecteur cloud) |
| Cap. 27 Drift | C2 | `/audit/drift` | Arbre de 256 trajectoires sous l'hypothèse nulle : E[e] ≤ 1, P(alerte) ≤ α | implémenté (pré-engagement à déclarer) |
| Cap. 23 Contrefactuel | C2 | `expected_loss_by_decision` dans VoI | Tests VoI | partiel (hypothétique sous loi déclarée, aucun effet causal) |
| Cap. 28 Vérification d'essaim | C2 | `/independence/quorum` | Déduplication et budgets ; oracle sur 400 cas | partiel (non byzantin) |
| 22 Interopérabilité latente | C2 | expérience locale Qwen3-0.6B (Apache-2.0) | Transport du cache KV exact, logits identiques | **reste non démontré en hétérogène**. Seule la continuation sur la même architecture est démontrée. Le cache pèse 4 à 33 Mo contre 97 à 776 octets de texte. |

Chaque nouvelle route est exposée en REST, SDK Python, MCP et TypeScript. La parité est vérifiée
dynamiquement. La révocation de consentement est disponible en MCP. Elle reste distincte de la
révocation de certificats, qui est exclue du MCP.

## Défauts trouvés en relecture et corrigés

1. **Pulse, hypothèse statistique (C2)** : l'échangeabilité seule ne suffit pas. Contre-exemple :
   des unités toutes égales à une même pièce. L'hypothèse est désormais celle de tirages de
   Bernoulli indépendants par bras et strate ; les unités corrélées doivent être déclarées comme
   une seule unité.
2. **Pulse, protocole (C2)** : des règles Verify différentes pouvaient être comparées. Le protocole
   fige désormais `criterion_sha256`, la durée de vie, l'attente et le mode solo.
3. **Pulse, décision (C2)** : un candidat pouvait être à la fois recommandé et retiré. C'est
   désormais interdit dans le protocole et dans le moteur, avec un test de régression.
4. **Pool, concurrence (C3)** : la lecture se fait en une seule instruction SQL, donc sur un seul
   instantané.
5. **Pool, isolation (Claude)** : une organisation nommée sans réciprocité pouvait lire des comptes
   en SQL. Le consentement mutuel est désormais imposé par PostgreSQL, et la liste des partenaires
   est masquée.

## Restant ouvert (lots suivants)

- **Concepts non démontrés** : 14 TCP de l'attention, 16 OS agentique, 17 virtualisation,
  20 échanges multilatéraux, 21 autonomie graduée.
- **Concept 22** : interopérabilité hétérogène.
- **Capacités** : 7 Experiment Vault, 9 Execution Passport, 13 Context Loss, 15 Temporal
  Verification, 16 Memory Contradiction, 20 Reversibility, 26 Permission Proof.
- **Pulse** : une variante valide à tout instant, par e-processus (le drift de C2 peut servir de
  base) ; l'allocation des tests reste heuristique.
- **Mutualisation** : pas de confidentialité différentielle. Deux lectures faites avant et après une
  révocation révèlent la différence ; ce risque est documenté.
- **Matrice** : `matrix-t76.json` n'a pas été modifiée sans l'accord de Codex1. Les statuts proposés
  ci-dessus restent à y reporter après validation croisée.

## Reproduire

```
. .local/t75/env.sh
.local/claude-venv/Scripts/python -m pytest -p no:cacheprovider -q
python -m scripts.distribution <dossier>   # deux fois, comparer les SHA-256
.local/claude-venv/Scripts/python scripts/t75_pilot.py --work <neuf> --server <zip> --client <zip> --t74-server .local/releases/t76/ais-v6-server.zip --t74-client .local/releases/t76/ais-v6-client.zip
```

Documentation de Pulse : [pulse-trials.md](pulse-trials.md). Documentation de Codex1 :
[T77-C1.md](T77-C1.md).
