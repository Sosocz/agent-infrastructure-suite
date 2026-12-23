# Audit produit — Agent Infrastructure Suite

Rédigé par claude le 15/12 à 01:30, pendant le relais de codex1 et codex2. Document interne en français. La documentation destinée aux clients est en anglais (`docs/`).

Objectif fixé par Soso : qu'un développeur externe puisse aller de l'inscription jusqu'à l'exploitation des huit API.

## 1. Ce qui existe

| Bloc | État | Preuve |
|---|---|---|
| Moteurs déterministes (coverage, contract, economics, failures, datasets, transfers, experiments, knowledge, trust) | **Terminé**, validé par oracles indépendants (R1–R2, 0 désaccord) | `backend/engines/`, `research/validation/` |
| API des 8 produits sous `/v1` | **Terminé fonctionnellement**. Coverage, Contracts, Economics : V1. Les 5 autres : prototypes testés localement | 57 routes, `schemas/openapi.json` |
| Missions, preuves, relecture historique, politiques 1 à 3 | **Terminé** | `backend/missions.py`, `history.py` |
| Certificats signés DSSE/Ed25519 (R13), rotation, révocation, vérificateurs Python et TypeScript | **Terminé** (banc adverse de 29 cas) | `backend/attestations.py`, `sdk/typescript/src/verify.ts` |
| Multi-locataire : clés `X-API-Key` hachées, RLS PostgreSQL, rôles agent/observer/reviewer/manager/reader, droits par module | **Terminé** | `backend/core.py`, migration 0001 |
| Journal d'usage par requête réussie | **Partiel** : écrit, jamais lu ni exposé | table `usage_log` |
| Console Next.js | **Partiel** : missions Coverage/Contract/Economics en lecture, avec une clé serveur unique | `apps/dashboard` |
| SDK Python et TypeScript | **Partiel** : missions, Coverage, Contracts, Economics et certificats. Rien pour les 5 autres produits | `sdk/` |
| Compose (db, api, console) | **Partiel** : configuration validée, images jamais démarrées (Docker absent) | `docker-compose.yml` |
| R11 inspection adaptative, R12 recalcul hybride, R15 audit statistique | **Moteurs expérimentaux** non exposés | `backend/engines/adaptive.py`, `trust.py`, `audit.py` |
| Documentation | **Partielle** : README en français, aucun guide client | `README.md`, `docs/references.md` |

## 2. Ce qui manque pour un développeur externe

| Besoin | État |
|---|---|
| Inscription, connexion, sessions, vérification d'e-mail | **Manquant** |
| Organisations, membres, invitations, rôles humains | **Manquant** : une organisation n'existe que par une clé créée en CLI avec accès direct à la base |
| Création, liste et révocation de clés API en libre-service | **Manquant** : CLI `backend.admin` seulement |
| Offres, droits par offre, quotas, compteurs d'usage, préparation de facturation | **Manquant** |
| Portail développeur (inscription → clés → usage → docs) | **Manquant** |
| Interfaces des 5 produits secondaires et d'Agent Trust | **Manquant** |
| SDK pour FailureBank, Datasets, Transfers, Experiments, Knowledge | **Manquant** |
| Serveur MCP | **Manquant** |
| R15 contractuel (deux modes : exhaustif ou statistique avec politique fixée avant exécution) | **Manquant** : décision de Soso du 15/12 |
| Tests de sécurité, concurrence, performance et isolation dédiés | **Partiel** : isolation et concurrence testées ponctuellement |
| Préproduction | **Manquant** : Compose de développement seulement |
| Documentation client en anglais | **Manquant** |
| Démonstrations avec de vrais agents | **Manquant** : seulement des exemples synthétiques |

## 3. Décisions de conception pour la suite

Elles restent dans le périmètre : aucun nouveau moteur, et les recherches servent le produit.

1. **Comptes.**
   - Nouvelle couche `/v1/account` et `/v1/orgs/{org}`, authentifiée par session (`Authorization: Bearer`), distincte des clés API machine.
   - Mots de passe en scrypt (bibliothèque standard).
   - Jetons de session et de vérification aléatoires, stockés seulement hachés.
2. **Rôles humains** : owner, admin, developer, viewer. Ils ne se confondent pas avec les rôles de clé (manager, agent, observer, reviewer, reader). Une clé ne donne jamais plus que ce que l'offre autorise.
3. **Offres et quotas.**
   - Offres statiques versionnées : modules autorisés, requêtes par mois, clés maximales.
   - Compteur mensuel par organisation et par produit, incrémenté dans la transaction de la requête.
   - Dépassement : HTTP 429 `quota_exceeded`.
   - Facturation **préparée** : aperçu de facture calculé sur l'usage, aucune connexion à un prestataire de paiement sans autorisation.
4. **R15** : contrat en `certification_mode` `exhaustive` (défaut) ou `statistical` (risque, prior et tolérance fixés à la création et immuables).
   - Les obligations critiques sont exclues de l'échantillon et vérifiées une à une.
   - Les certificats statistiques portent `guarantee: "statistical"` et `risk_limit` dans un schéma v2. Le v1 reste inchangé.
5. **MCP** : serveur stdio sans dépendance nouvelle (JSON-RPC 2.0), qui expose les huit produits par le SDK Python.
6. **Agents réels** : scripts de démonstration avec agent pluggable. Un vrai LLM n'est utilisé que si Soso fournit une clé : aucun appel externe sans accord.

L'avancement détaillé et la reprise pour Codex sont dans `coord/claude.md`.
