# État de l'art V1 — positionnement des huit moteurs et du Trust Engine

Auteur : `claude` · 2026-12-14 · v0.1.

**Statut des sources.**
- Projets open source : README lus en local dans `.local/*.md`, au commit indiqué (relevé par codex2 dans `.local/sources.json`).
- Standards (RFC, W3C, FIPS) et articles classiques : **cités de mémoire**. Numéros, dates et intitulés sont à
  revérifier avant toute publication externe. Aucun résultat chiffré de ces travaux n'est repris ici.
- Ce document ne revendique **aucune innovation scientifique**. Il situe le projet et indique ce qu'on réutilise.

## Synthèse

Les briques techniques existent toutes séparément : hachage et arbres de Merkle, statistiques binomiales,
tri topologique, cache à TTL, suivi d'expériences, suivi de coûts LLM, politiques déclaratives.
L'apport défendable du projet n'est **pas algorithmique**. Il tient en trois points :
1. **La séparation systématique entre ce que déclare l'agent et ce qu'atteste un observateur indépendant**, sur chaque
   moteur. Les outils d'observabilité LLM (Langfuse, LiteLLM, MLflow) enregistrent ce que le système rapporte sur lui-même.
2. **Des décisions exactes et non compensatoires** : entiers et rationnels, conjonction de Kleene. Les tableaux de
   bord d'évaluation agrègent plutôt par moyennes et scores.
3. **Un contrat fixé avant exécution** et des instantanés scellés à la clôture, qui permettent d'expliquer chaque décision
   par des faits observables.

Il faudra le démontrer par le pilote (`PROJET.md` : omissions réellement retrouvées, faux positifs, temps d'intégration),
pas par l'argument.

## Par moteur

### 1. Coverage
- **Existant.** Couverture de code (instructions, branches) : métrique classique du test logiciel, mais elle mesure
  l'exécution, pas la complétude d'un livrable métier. Matrice de traçabilité des exigences : c'est la même idée de
  manifeste d'obligations, mais en général non attestée. Rapprochement comptable (ce qui est attendu face à ce qui est
  constaté). Validation de données par attentes (Great Expectations : README non récupéré, limite de débit GitHub).
  Évaluation par scénarios (HELM, `stanford-crfm/helm@63754d05db6f`) : elle couvre des scénarios d'évaluation, pas les
  pièces d'une mission. Enveloppes d'événements de traitement (OpenLineage `@807fcc5a0d20` : run/job/dataset).
- **Écart comblé.** Rien de ce qui est listé ici ne distingue de façon native `déclaré par l'agent` et `attesté avec preuve`,
  avec la liste exacte des pièces manquantes et des pièces sur-déclarées (D1).
- **À réutiliser.** Aligner l'enveloppe `Event` sur les attributs CloudEvents 1.0 (`id`, `source`, `type`, `time`,
  `specversion` ; `cloudevents/spec@dc588a254d1d`). Notre `Event` en est déjà très proche (`event_id`, `event_type`,
  `timestamp`, `schema_version`). Un adaptateur CloudEvents/OpenTelemetry suffirait à brancher les pipelines existants.

### 2. Contract
- **Existant.** Design by Contract (Meyer, Eiffel) : préconditions et postconditions sur du code. SLA/SLO : objectifs
  de service mesurés sur une fenêtre. Politique déclarative (OPA/Rego, `open-policy-agent/opa@959666fcca86`, Apache-2.0).
  Validation de format (JSON Schema, `python-jsonschema@d193205d6f28`, MIT).
- **Notre position.** Les règles V1 sont une conjonction de 6 clauses fermées. Un moteur de politiques ou de contraintes
  n'est **pas justifié** à ce stade (`PROJET.md` : « seulement si la complexité des règles le justifie »).
  À réévaluer si les clients demandent des règles composées, auquel cas Rego est le candidat sous licence Apache-2.0.
- **Point fort.** La non-rétroactivité (contrat figé avant la première observation) est rare dans les outils
  d'évaluation, qui fixent souvent les seuils après coup.

### 3. Economics
- **Existant.** Suivi des coûts LLM par appel et par modèle (LiteLLM `@d46c1b589704`, Langfuse `@f880df29212a`).
  Répartition des coûts d'infrastructure (OpenCost `@e1e8306e30ec`). Spécification FinOps **FOCUS** (FinOps Open Cost
  and Usage Specification) : elle distingue plusieurs notions de coût (facturé, effectif, catalogue, contractuel).
- **Notre position.** La distinction `estimated` / `billed` et la réconciliation par `charge_id` correspondent à un
  sous-ensemble de FOCUS. **Recommandation** : documenter la correspondance avec les colonnes FOCUS pour faciliter les
  imports FinOps. Le coût par **résultat validé** (D8), avec un dénominateur attesté, n'est pas proposé tel quel par
  les outils cités, qui rapportent un coût par appel, par trace ou par ressource.
- **Licences.** LiteLLM et Langfuse ont des répertoires `enterprise`/`ee` sous licence différente (`NOASSERTION` dans
  le relevé). Ne réutiliser **aucun** code de ces répertoires.

### 4. FailureBank
- **Existant.** Bases d'incidents et postmortems. Taxonomies de défauts (l'analogie CWE). Recherche plein texte
  (BM25, Robertson et Zaragoza) et similarité de Jaccard. Graphes de connaissances temporels (Graphiti `@2ea89a21dff7`,
  validité des arêtes dans le temps). Bases vectorielles (Qdrant `@9195906acdca`), reportées faute de besoin mesuré.
- **Statistique.** Proportion binomiale : l'intervalle de Wald est connu pour sa mauvaise couverture aux petits effectifs.
  On lui préfère Wilson (1927), Agresti–Coull (1998), ou Jeffreys (bêta a posteriori), comparés par Brown, Cai et
  DasGupta (2001). Le modèle bêta-binomial et la règle de succession de Laplace correspondent au choix actuel `Beta(1,1)`.
- **Notre position.** L'apport est méthodologique : refuser d'estimer un risque sans dénominateur (P20), et séparer
  la fréquence des causes du risque d'échec (D13). Ce n'est pas un nouvel estimateur.

### 5. Dataset Passport
- **Existant.** Arbres de Merkle (Merkle, 1987). Journaux transparents (RFC 6962 Certificate Transparency, puis RFC 9162),
  dont nous reprenons **exactement** la construction (preuve P-M1). Versionnement de données par adressage de contenu
  (DVC `@b59add99ee66`, Apache-2.0 ; lakeFS `@9ae6d089a08a`, **Business Source License 1.1** : à ne pas intégrer).
  Documentation de jeux de données (Datasheets for Datasets, Gebru et al. ; Data Cards ; format Croissant de MLCommons).
  Provenance (W3C PROV-O : entité, activité, agent). Identifiants de licence SPDX. Signature et attestation de la chaîne
  logicielle (in-toto, Sigstore, SLSA).
- **Notre position.** Typer **chaque** champ par niveau de preuve (`computed | declared | attested`, D16), pour ne jamais
  présenter une déclaration de licence comme vérifiée. Les formats cités documentent ces champs, mais ne distinguent
  pas en général ce qui est recalculable de ce qui est affirmé.
- **À réutiliser.** Le vocabulaire PROV-O pour la lignée (`wasDerivedFrom`, `wasGeneratedBy`), et les identifiants SPDX.

### 6. Agent Transfer
- **Existant.** Tri topologique (Kahn, 1962). Checkpoint/restart. Exécution durable par rejeu d'historique
  (Temporal `@29ee1fc4c149`). Points de sauvegarde de graphes d'agents (LangGraph `@895626de1f18`). Protocoles
  inter-agents : A2A (`@36bf3f4f9518`, cycle de vie des tâches) et MCP (`@9d18f6cc55b5`, outils et ressources).
- **Notre position.** Les points de sauvegarde existants sont **propres à un framework**. Notre format vise la portabilité
  entre frameworks. Il ne transmet que la frontière des résultats requis (P35), vérifiés par empreinte (P37), et jamais
  de permission (P36). Le JSON canonique RFC 8785 permet d'identifier un export de façon stable (D19).

### 7. Experiment Vault
- **Existant.** Suivi d'expériences (MLflow `@01e85efcc5d1`, DVC experiments). Badges ACM des artefacts (disponible,
  fonctionnel, reproduit, répliqué). Checklists de reproductibilité des conférences ML. Comparaison avec tolérance à la
  `math.isclose` (PEP 485). Test d'équivalence TOST (Schuirmann, 1987). Non-associativité du flottant (IEEE 754), source
  connue de non-déterminisme.
- **Notre position.** Une politique de comparaison **figée avant** la ré-exécution (P41), et un statut
  `not_reproducible(raison)` qui dit pourquoi on ne peut pas conclure (D21). MLflow enregistre les runs mais ne tranche pas
  la reproduction.

### 8. Knowledge Expiration
- **Existant.** Cache HTTP (RFC 9111 : `max-age`, `Age`, contenu périmé) et revalidation conditionnelle par `ETag`
  (RFC 9110). TTL DNS. Fenêtres de validité des certificats. Modélisation bitemporelle (temps de validité et temps de
  transaction). Arêtes temporelles de Graphiti.
- **Notre position.** Il s'agit de la sémantique standard du TTL appliquée à des **connaissances d'assistant**, avec
  revalidation déclenchée par un changement de version (P45). La fraîcheur exponentielle `2^(−a/h)` est explicative et
  sans effet sur la décision (P47). Ce n'est pas une contribution.

### 9. Agent Trust Engine
- **Existant.** Logique trivalente de Kleene (conjonction forte = minimum). Aide à la décision multicritère :
  règles **conjonctives non compensatoires** face aux sommes pondérées compensatoires.
- **Notre position.** `trust.assess` est une règle conjonctive en logique K3 (preuve P-R1). C'est un choix délibéré,
  conforme au mandat (« ne pas masquer une violation critique derrière une moyenne »), pas une nouveauté.

## Pistes de recherche réellement ouvertes (à démontrer, rien de revendiqué)

1. **Attestation sans confiance totale dans l'observateur.** Aujourd'hui, l'observateur est cru dès qu'il fournit une
   empreinte. Piste : un échantillonnage de contre-vérification (re-calcul d'une fraction `f` des empreintes par un tiers)
   avec une borne sur la probabilité de non-détection d'un taux de fraude `τ`, soit `(1 − τ)^{f·n}`. Il faudra un protocole de mesure.
2. **Coût par résultat validé comparable entre groupes.** Il faudra définir des groupes comparables (même manifeste,
   même politique d'attestation) avant toute comparaison entre modèles, sinon le biais de sélection domine.
3. **Risque d'échec avec cadre d'échantillonnage incertain.** Comment corriger quand les réussites sont sous-déclarées ?
   C'est hors V1, et à documenter comme une limite.
