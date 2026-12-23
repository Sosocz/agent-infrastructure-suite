# Reçu de preuve, version 1 (proposition expérimentale)

But : qu'une organisation transmette ce que ses essais prouvent, sans ses données, et qu'une autre puisse continuer.

```json
{
  "evidence_receipt": 1,
  "claim": {"agent": "support-v2@sha256:…", "metric": "solved", "above": 0.6, "population": "telecom-v1@sha256:…"},
  "by": "https://lab-a.example",
  "announced": "2026-12-23T16:00:00Z",
  "tasks": ["sha256:…", "sha256:…"],
  "after": ["sha256 des reçus lus avant de commencer"],
  "e": 6.2
}
```

| Champ | Règle |
|---|---|
| `claim` | Comparé octet pour octet après tri des clés. Deux affirmations différentes ne se combinent pas. |
| `tasks` | Empreinte du contenu de la tâche. Elle révèle à qui possède déjà la tâche qu'elle a servi. Une tâche devinable demande un sel commun aux participants. |
| `announced` | Publié **avant** les essais. Une annonce sans reçu est un échec caché visible. |
| `after` | Permet de vérifier que les tâches déjà utilisées ont été écartées. |
| `e` | e-valeur calculée par `betting` sur les tâches nouvelles seulement. |

Règle d'usage : écarter d'abord les tâches des reçus lus. La fusion est alors un simple produit, aussi puissante que le partage de toutes les données dans nos essais. Si des tâches restent communes, `evidence` prend une moyenne prudente, nettement moins puissante.

Ce que le reçu ne prouve pas : l'honnêteté de l'auteur. Il doit être signé (enveloppe DSSE des certificats AIS) et l'observateur doit être indépendant du producteur (D-14). Aucun raccordement au cœur n'est fait.

Antériorité : mathématiques publiées, voir PROTOCOLE.md section J. Format non trouvé ailleurs après une recherche courte : ce n'est pas une preuve d'absence.
