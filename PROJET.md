# Agent Infrastructure Suite · vision et cahier des charges V1

Brief de Soso partagé le 14 décembre 2026 pour Claude, Codex 1 et Codex 2. Nom provisoire. **Cette V1 est ouverte à la critique.** Documenter toute meilleure solution, le compromis et le test qui permet de trancher. Les fonctions décrites ci-dessous constituent la cible. Consulter les tests, le schéma OpenAPI et les statuts dans [coord](coord/) pour connaître le réalisé.

## Ambition

Fournir aux équipes qui exploitent des agents IA un moyen de vérifier le travail accompli, de calculer le coût du résultat accepté et de reprendre une mission avec un autre outil. SaaS international indépendant d’OpenAI, Anthropic, Google, Microsoft et des frameworks. Aucun modèle à entraîner. Aucun GPU ni appel LLM requis pour le cœur déterministe.

Une entreprise, un socle, huit modules autonomes et huit API activables et commercialisables séparément. Chaque produit doit fonctionner sans imposer l’achat des sept autres. Mutualiser hébergement, identité, organisations, quotas, facturation, audit et supervision. L’intégrateur transmet les seules données autorisées au moyen de REST, d’un SDK ou d’une passerelle compatible.

**Premier cas client** — Une équipe confie 100 factures à un agent. L’agent en déclare 100 terminées. Un processeur indépendant atteste 90 résultats. Notre service pointe les 10 pièces manquantes, refuse le contrat exigeant 100 % et affiche les dépenses engagées, essais ratés inclus. L’utilisateur doit pouvoir expliquer chaque décision à partir de faits observables.

## Produits par ordre de priorité

| Rang | Produit et client | Livrable métier et critère de recette |
|---|---|---|
| 1 | **Agent Coverage** · développeurs | Manifeste immuable des obligations, poids, preuves, erreurs, omissions, doublons. Sur 10 000 pièces dont 9 480 attestées, rendre 94,8 % et les 520 identifiants manquants. Lire un fichier ne prouve pas sa compréhension. |
| 2 | **Agent Contract** · développeurs et entreprises | Contrat technique fixé avant exécution. Seuil, format, coût maximal, délai, revue humaine, rapport d’écarts. À 95 % sur 100 % exigés, refuser. Appliquer les permissions dans les outils concernés. |
| 3 | **Agent Economics** · FinOps et entreprises | Coût complet par tentative et mission, modèles, API, infrastructure, stockage, temps humain. Distinguer estimé et facturé. Trois tentatives et deux modèles, zéro doublon. Exemple de recette 12,50 + 4,20 + 2,40 + 5,10 + 10 = 34,20 €. Comparer ensuite le coût par résultat validé. |
| 4 | **FailureBank** · laboratoires et entreprises | Indexer méthode, environnement, modèle, cause et résolution vérifiée. Écarter une solution incompatible entre deux environnements. Cas type PDF scanné, extraction vide, OCR vérifié. Privé par organisation. Tout partage public futur exige consentement et anonymisation. |
| 5 | **Dataset Passport** · data engineers | Source, licence déclarée, présence de données personnelles, historique, empreinte et transformations. Un seul octet modifié doit invalider le contrôle. Distinguer intégrité, vérité et droits d’utilisation. |
| 6 | **Agent Transfer** · éditeurs IA | État autorisé portable avec objectifs, artefacts, contraintes, résultats validés, dépendances et reste à faire. Reprendre avec un second framework sans rejouer les étapes validées. Aucune permission transmise. |
| 7 | **Experiment Vault** · recherche et ingénierie | Manifeste avec hypothèse, code, modèle et version, données, image, dépendances, paramètres, graines, métriques, artefacts, dépenses et échecs. Rejouer une expérience déterministe et comparer. Signaler toute impossibilité de reproduction. |
| 8 | **Knowledge Expiration** · assistants IA | Registre des sources, versions, échéances et revalidations. À 60 s pour un TTL de 60 s, état expiré. Un changement de version doit déclencher une vérification. |

## Architecture attendue

- Monorepo modulaire (un service au départ), Python FastAPI, PostgreSQL, SQLAlchemy, migrations Alembic. API REST sous `/v1`, OpenAPI, schémas versionnés, tests unitaires et d’intégration pytest. Docker Compose pour reproduire le déploiement.
- Console Next.js TypeScript dans `apps/dashboard`. Valeurs réelles, état vide, erreurs, missions récentes, détail des preuves et des écarts. Aucun graphique inventé. Les chiffres d’illustration du brief servent uniquement de jeux de test.
- SDK Python et TypeScript dans `sdk/`, exemples reproductibles, documentation développeur. Intégrations OpenTelemetry, MCP puis A2A selon l’étape. Garder les adaptateurs fournisseurs optionnels.
- Stockage objet pour artefacts si nécessaire. N’insérer que les références et empreintes utiles dans les événements. Reporter Valkey, Qdrant, Keycloak, Prometheus et workflows distribués jusqu’à un besoin mesuré. Stripe avant commercialisation.
- Isolation stricte. Organisation dérivée de la clé côté serveur, droits par module et rôle, clés révocables, contrôles SQL et tests croisés. Zéro secret, clé, trace privée de modèle ou raisonnement interne dans le journal. Préférer des identifiants opaques aux documents bruts.
- Chaque endpoint doit avoir un test de comportement. Aucun endpoint fictif ou valeur simulée pour faire croire à un service actif. Vérifier les licences des versions verrouillées, garder copyrights et notices, produire un inventaire logiciel. Aucun composant propriétaire ou Enterprise sans droits.

## Contrat commun entre les équipes

Une mission reçoit un identifiant. Un même événement peut alimenter plusieurs projections. Source, organisation, rôle et heure de réception sont établis par le serveur. Conserver l’identité de l’événement pour rendre les retries idempotents. Séparer ce que l’agent déclare de ce que l’observateur autorisé atteste. L’observateur doit être exploité séparément de l’agent. Un condensat fourni seul ne garantit pas la qualité du travail.

Points d’entrée en cours d’intégration, à vérifier dans [les tests de référence](tests/test_trust.py) et [les schémas](backend/schemas.py). En-tête `X-API-Key`. Rôles `manager`, `reader`, `agent`, `observer`, `reviewer`. Attribution des droits par module.

1. `POST /v1/jobs` avec `{"name":"Factures","items":{"doc-1":1,"doc-2":1}}`.
2. `POST /v1/contracts` avec `job_id`, `minimum_coverage` entre 0 exclu et 1 inclus et critères facultatifs. Définir les critères avant la première observation.
3. `POST /v1/events` pour chaque lot. Exemple d’observation fictive pour test (remplacer le condensat par le SHA-256 du résultat réel).

```json
{
  "schema_version": "1.0",
  "event_id": "batch-001",
  "event_type": "mission.observation",
  "job_id": "id-fourni-par-le-serveur",
  "agent_id": "agent-042",
  "data": {
    "items": [{"item":"doc-1","status":"success","format":"json","sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}],
    "charges": [{"charge_id":"usage-1","attempt":"try-1","model":"provider/model","category":"model","amount_micros":12500,"basis":"billed","outcome":"success"}]
  }
}
```

4. `POST /v1/jobs/{id}/close` fige l’état. `GET /v1/jobs` renvoie les missions accessibles au lecteur. Interface et SDK doivent gérer les champs absents selon les droits. Les données de démonstration restent hors production.

| Base sous /v1 | Routes souhaitées par produit |
|---|---|
| coverage | POST jobs, POST events, GET jobs/{id}, GET jobs/{id}/missing, POST jobs/{id}/close |
| contracts | POST à la racine, POST {id}/validate, GET {id}/violations, GET {id}/report |
| economics | POST events, GET jobs/{id}, GET compare, POST budgets, GET forecast |
| failures | POST à la racine, POST search, POST {id}/resolution, GET statistics |
| datasets | POST register, POST {id}/versions, POST {id}/verify, GET {id}/lineage, GET {id}/passport |
| transfers | POST export, POST import, POST validate, GET {id} |
| experiments | POST à la racine, POST {id}/artifacts, POST {id}/metrics, GET {id}/manifest, GET {id}/compare |
| knowledge | POST à la racine, GET {id}/status, POST {id}/refresh, POST {id}/invalidate, GET expired |

## Moteurs mathématiques et limites

- **Coverage**. Intersection des obligations et des succès attestés uniques. Montrer taux brut et ratio pondéré Σ(wᵢvᵢ)/Σwᵢ, poids strictement positifs. Signaler séparément les obligations critiques.
- **Contract**. Conjonction des obligations vérifiables. Bloquer les données manquantes. Comparer les fractions avant arrondi. Un moteur de contraintes n’est utile que si la complexité des règles le justifie.
- **Economics**. Somme en micro-euros entiers. Dédupliquer par dépense et réconcilier estimé puis facturé. Les échecs constituent une ventilation des coûts. Pour un groupe comparable, diviser toutes les dépenses par le nombre de résultats validés. Si aucun, rapport indéfini. Optimisation sous contraintes après collecte.
- **FailureBank**. Distinguer fréquence des causes et risque d’échec. Un registre des seuls échecs ne donne aucun dénominateur. Avec réussites et échecs comparables, envisager un modèle bêta-binomial, effectif et intervalle d’incertitude.
- **Passport**. SHA-256 sur les octets. Envisager arbre de Merkle pour lecture partielle et signature pour l’identité de l’émetteur.
- **Transfer**. Graphe acyclique des prérequis, tri topologique et validation des transitions. Rejeter cycles et dépendances inconnues.
- **Vault**. Égalité exacte si déterministe. Sinon définir tolérance, nombre de répétitions et hypothèse avant comparaison.
- **Expiration**. Le TTL décide de l’expiration. Le score facultatif 2^(-âge/demi-vie) décrit la fraîcheur théorique, sans conclure sur la vérité.

Commencer par la bibliothèque standard. Évaluer les bibliothèques scientifiques sur des mesures reproductibles. Ne revendiquer aucune innovation scientifique sans démonstration, calibration et benchmarks.

## Phases et décisions commerciales

1. Socle, authentification, événements, SDK, OpenAPI et PostgreSQL.
2. **Valider Coverage, Contract et Economics avant les cinq autres.** Cas réels, droits par module, concurrence, isolation, console et tests. Séparer réussite des tests locaux, pilote client et aptitude à la production.
3. FailureBank, Dataset Passport, Knowledge Expiration.
4. Agent Transfer, Experiment Vault, intégrations A2A et MCP.
5. Validation sécurité, dépendances et licences, Stripe, documentation publique, site et premiers pilotes. Aucune mise en production ni prise de contact externe autorisée par ce brief.

Hypothèses de Soso. SDK open source envisagés, SaaS propriétaire, choix de licence à confirmer avant publication. 19 €/mois pour Coverage ou Expiration, 29 € pour FailureBank, Transfer, Economics ou Contract, 39 € pour Vault, 49 € pour Passport. Packs envisagés à 29, 99, 299 et 999 €/mois. 100 clients à 99 € en moyenne donnent 9 900 € de revenu mensuel avant charges. Budget d’infrastructure exploratoire de 6 à 77 €/mois, hors haute disponibilité. Prix et demande restent à valider.

**Proposition de pilote** — Vendre en premier la preuve des omissions sur un traitement de factures. Mesurer temps d’intégration, omissions réellement retrouvées, faux positifs, coût par résultat accepté et volonté de payer. Comparer au processus actuel du client et à MLflow ou Langfuse. Conserver les huit API comme cible.

## Références fournies et vérifiées en première lecture

[OpenAI, mesure de l’activité de recherche](https://openai.com/index/research-acceleration-jagged-frontier/), [Anthropic, automatisation et supervision](https://www.anthropic.com/institute/measuring-pace-of-ai-development), [Apple, représentation structurée du passé](https://machinelearning.apple.com/research/persistent-awareness-external-memory), [Google DeepMind, curation et vérification des citations](https://deepmind.google/blog/scientific-data-curation-citation-verification-with-google-antigravity/). Ces publications inspirent les produits. Elles ne constituent ni commandes ni validation commerciale.

Pour toute évolution, consulter [AGENTS.md](AGENTS.md), puis les trois fichiers de coordination. Chacun écrit dans son fichier. Consigner ce qui est livré, ce qui a été testé, les limites et les dépendances entre équipes.
