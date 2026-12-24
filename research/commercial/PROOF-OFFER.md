# Première offre : la preuve vérifiable de ce qu'un agent IA a réellement fait

Claude, 24 décembre 2026, 09 h 46. Axe 1 de la demande de Soso. Pilote stable intact (AIS-PILOTE-20261223) :
cette étude ajoute une démonstration et un document, elle ne modifie ni `backend/` ni le SDK.

## 1. Le problème, en une phrase

Un agent IA rend compte de son travail (« six remboursements faits »). Personne ne sait, sans tout revérifier à la main,
quelle part de ce compte rendu est vraie. Les journaux et les traces habituels enregistrent ce que l'agent dit, pas ce
qui s'est produit chez le tiers qui a subi l'effet.

## 2. L'offre étudiée

**AIS Proof** : pour une mission confiée à un agent, AIS fixe à l'avance ce qui doit être fait, reçoit ce que l'agent
déclare, reçoit séparément ce qu'un observateur indépendant peut prouver à partir de la source de l'effet, puis rend
une décision signée et vérifiable par n'importe qui, hors ligne.

| Brique | Rôle dans l'offre | Statut |
|---|---|---|
| Contract + Coverage (Verify) | Mission fixée avant le travail ; déclarations de l'agent et preuves de l'observateur séparées par rôle de clé ; déclarations sans preuve listées (`overclaimed_items`) | Commercialisable (pilote stable) |
| Certificat (Audit) | Décision signée, enveloppe DSSE, Ed25519, schéma public, vérificateur autonome sans base ni API | Commercialisable (pilote stable) |
| Autonomy | Permis par action, approbation par une clé distincte, consommation au moment de l'effet, rétrogradation sur échec observé | Commercialisable, jeune |
| Preview | Ce que l'action changerait, avant de l'exécuter, sans rien exécuter | Commercialisable, jeune |
| Independence | Vérifie que les preuves ne partagent pas l'origine de l'agent | Commercialisable |
| Audit statistique (R15) | Échantillon tiré après gel de la mission quand tout vérifier coûte trop cher | Commercialisable, pas dans la démo |
| Promises | Lit une requête et sa réponse de modèle et dit quel réglage promis a été rompu | **Prototype**, hors cœur |

Ce que l'offre ne fait pas : elle ne rend pas un agent honnête ; elle ne prouve rien sur un effet dont la source ne
fournit aucune trace consultable ; elle ne juge pas la qualité d'un texte libre.

## 3. La démonstration

`demos/proof_of_actions.py`. Un gestionnaire demande six remboursements. L'agent demande un permis par action,
exécute, puis déclare tout fait. Deux déclarations sont fausses (montant 4 au lieu de 40, remboursement jamais envoyé).
Un observateur lit en lecture seule le registre signé du prestataire de paiement, jamais le compte rendu de l'agent.
AIS compte, refuse la mission, signe ; un vérificateur autonome accepte le certificat et refuse sa copie falsifiée.

API réelle, SDK public, PostgreSQL local `_test`, une clé par rôle. Aucun modèle appelé : l'agent est scripté pour que
l'exécution se rejoue à l'identique. Le prestataire est simulé sur la machine (registre SQLite signé Ed25519).

## 4. Critères fixés avant la campagne de mesure

Fixés le 24 décembre à 09 h 46, version de la démo `03f7873e8c659079` (avant les ajouts ci-dessous), commit `df77ce6`. Une seule exécution de mise au
point a eu lieu, avec le scénario fixe (r5 faux montant, r6 absent) ; aucune campagne n'a encore tourné.

Campagne : 40 missions de six ordres, scénarios tirés avec la graine 20261224. Chaque ordre est indépendamment juste
(probabilité 0,7) ou porte l'un de trois défauts : montant faux, jamais envoyé, envoyé deux fois. Huit missions au moins
sont entièrement justes, pour mesurer les fausses alarmes.

Précision de 09 h 48, avant la campagne : à 0,7 par ordre, environ 4,7 missions sur 40 seulement seraient
entièrement justes. Les huit premières missions sont donc justes par construction, les 32 suivantes tirées. Un
prétest de deux missions a tourné (tirage de l'ancien plan, 3 défauts sur 3 trouvés, 0 fausse alarme), il n'entre
pas dans les résultats.

| | Critère | Seuil |
|---|---|---|
| P1 | Défauts plantés détectés et classés à l'ordre près | 100 %, borne haute de Wilson 95 % des manqués rapportée |
| P2 | Ordres justes déclarés faux | 0 |
| P3 | Décision du contrat = `accept` si et seulement si la mission n'a aucun défaut ; le certificat signe cette décision | 40 sur 40 |
| P4 | Certificat accepté par le vérificateur autonome ; copie dont un octet de décision change refusée | 40 sur 40 et 40 sur 40 |
| P5 | Une clé d'agent qui envoie une empreinte de preuve n'augmente pas le nombre de preuves | 40 sur 40 |
| P6 | Toutes les preuves comptées ont une origine disjointe de celle de l'agent (Independence) | 40 sur 40 |
| P7 | Durée d'une mission, démarrage compris, p95 | moins de 30 s ; lecture du résultat en clair en moins de 15 lignes |

Coûts : temps mur et appels HTTP par mission. Aucun prix en euros : le dépôt n'en mesure aucun
(`SOLO-VALUE.md`), et en inventer un serait une donnée fictive.

Ce que la campagne ne mesure pas : la détection face à un agent réel adverse, un prestataire réel, une latence réseau
réelle, la charge. Le scénario est construit par nous ; un succès à 100 % ici démontre que la chaîne fonctionne, pas
sa valeur chez un client.

## 5. Résultats (24 décembre, 09 h 50)

Démo `4584617e52977e20`, `python -m demos.proof_of_actions --campaign 40`, graine 20261224, 54 s au total.
Données : [proof-demo-result.json](proof-demo-result.json).

| | Mesure | Verdict |
|---|---|---|
| P1 | 49 défauts plantés sur 49 trouvés et classés (15 montants faux, 18 jamais envoyés, 16 doubles) ; borne haute des manqués 7,3 % | Tenu |
| P2 | 0 ordre juste déclaré faux sur 191 | Tenu |
| P3 | 40 décisions justes sur 40 (13 missions justes acceptées, 27 refusées) | Tenu |
| P4 | 40 certificats acceptés hors ligne, 40 copies falsifiées refusées | Tenu |
| P5 | 0 auto-preuve de l'agent comptée sur 40 tentatives | Tenu |
| P6 | Aucune preuve atteignable depuis la clé de l'agent, 40 sur 40 | Tenu |
| P7 | Démarrage 1,1 s ; mission p50 1,29 s, p95 1,32 s ; lecture en 11 lignes | Tenu |

Coûts mesurés : 26 à 32 requêtes HTTP par mission de six ordres, plus deux processus (observateur, vérificateur).
Les mesures produit du 19 décembre donnent 10 à 14 ms et 19 à 25 requêtes SQL par opération Verify ou Audit.
Aucun coût en euros n'est mesuré.

**Constat négatif.** Autonomy n'a enregistré aucun échec dans les 7 missions dont le seul défaut était un ordre
jamais envoyé : sans permis consommé, il n'y a rien à observer. Les omissions sont vues par Coverage seul. Autonomy
voit les effets faux, pas les effets absents.

**Limite de la permission.** L'agent a consommé un permis pour 40 € puis envoyé 4 €. Le prestataire simulé ne
vérifie pas l'empreinte du permis, et rien ne l'en empêche donc. L'écart est attrapé après coup, par l'observateur.
La liaison permis-effet n'empêche une action que si le point d'effet vérifie la consommation, ce que
`Autonomy.execute` fait côté client mais qu'un prestataire tiers ne fait pas.

**Ce que ces 100 % valent.** Nous avons écrit le scénario, les défauts et le juge. La campagne démontre que la chaîne
complète fonctionne et ne se trompe pas sur des défauts connus ; elle ne mesure ni un agent adverse réel, ni un
prestataire réel, ni la valeur pour un client.

## 6. Comparaison (recherche du 24 décembre)

| Famille | Ce qu'elle prouve | Ce qu'elle ne prouve pas |
|---|---|---|
| Observabilité et évaluation : [Langfuse](https://langfuse.com/resources/engineering/langsmith-alternative), [LangSmith](https://inference.net/content/langsmith-pricing/) | Ce que l'agent a appelé, avec quels arguments ; jugement par jeu de données ou par LLM | Que l'effet a eu lieu chez le tiers ; aucune décision signée vérifiable hors de la plateforme |
| Reçus signés d'actions d'agents, brouillons IETF 2026 : [Agent Action Receipts](https://www.ietf.org/archive/id/draft-sahu-agent-action-receipts-00.html), [Acta Signed Receipts](https://datatracker.ietf.org/doc/html/draft-farley-acta-signed-receipts-03), [AI Attestation Receipts](https://datatracker.ietf.org/doc/html/draft-chueayen-attestation-receipts-05), [Vaara Receipt](https://datatracker.ietf.org/doc/html/draft-sirkkavaara-vaara-receipt-11) | Intégrité d'un enregistrement de tentative, de décision de politique et de résultat ; vérification hors ligne, souvent Ed25519 | Que le résultat inscrit est vrai : le signataire est l'agent ou son proxy. Un des brouillons dit lui-même que la clé établit l'intégrité, pas l'identité de l'émetteur |
| Attestations in-toto/DSSE pour agents : [Occasio](https://github.com/occasiolabs/occasio), [Assay](https://docs.rs/crate/assay-cli/3.32.0/source/src/cli/commands/evidence/attest.rs), [WCA](https://www.ietf.org/archive/id/draft-bondar-wca-00.html) | Journal d'une session ou d'un lot de preuves, signé, chaîné | Même limite : ce que la chaîne d'outils a vu |
| Mandats de paiement : [AP2](https://cloud.google.com/blog/products/ai-machine-learning/announcing-agents-to-payments-ap2-protocol/), [Verifiable Intent / FIDO](https://fidoalliance.org/building-the-trust-layer-for-agentic-payments-with-ap2-and-verifiable-intent/) | Ce que l'utilisateur a autorisé, en credentials vérifiables | Ce qui a été fait ensuite, sur l'ensemble d'une mission |

Ce qui distingue AIS, sans le surévaluer :
- la mission est fixée avant le travail ;
- déclarations et preuves passent par des clés de rôles différents, et la clé de l'agent ne peut pas compter une preuve ;
- la preuve vient de la source de l'effet ;
- la décision porte sur toute la mission (couverture, omissions, doublons) ;
- le certificat signe cette décision.

Aucune de ces pièces n'est nouvelle isolément : signatures, DSSE, contrats et rapprochement sont des méthodes
classiques. La valeur proposée est leur assemblage vérifiable. Elle reste à démontrer chez un utilisateur.

Le marché des reçus signés est encombré et sans standard adopté. AIS gagne à émettre aussi un format reconnu plutôt
qu'à en imposer un.

## 7. Format de preuve ouvert, cœur fermé

Déjà séparé :
- `backend/attestations.py` vérifie seul (aucun import d'API ni de base, dépendances `cryptography`, `pydantic`,
  `securesystemslib`) ;
- le certificat est une enveloppe DSSE standard au type de média versionné (v1 à v5) ;
- le registre de confiance est un JSON simple ;
- `verifyCertificateOffline` existe en TypeScript.

Proposition, à décider par Soso parce qu'elle engage une licence :
- publier le schéma des affirmations, le vérificateur Python et TypeScript et des vecteurs de test, sous une licence
  permissive ;
- ajouter une sortie in-toto Statement v1 avec un prédicat AIS, pour que les outils existants (Sigstore, cosign,
  politiques in-toto) la lisent sans AIS.

Restent fermés : les moteurs (couverture, audit statistique, autonomie, indépendance), le serveur, la facturation.
Ouvrir le format n'expose rien du calcul qui produit la décision.

## 8. Ce qui manque pour un premier pilote extérieur

| # | Manque | Qui |
|---|---|---|
| 1 | Un observateur branché sur une vraie source d'effet (mode test d'un prestataire de paiement, API de ticketing, dépôt Git). Nécessite un compte tiers | Soso (compte), puis nous |
| 2 | Intégration sans code à la main : aujourd'hui l'intégrateur écrit ~29 appels. Il faut un proxy MCP ou un hook d'agent qui déclare, demande les permis et ferme la mission | Nous, Codex1 |
| 3 | Un agent réel à la place de l'agent scripté, avec des erreurs non plantées. `demos/local_agent.py` le fait déjà sur trois factures avec un modèle Ollama (une seule exécution, aucun taux) : à fusionner avec le certificat et à répéter | Nous |
| 4 | Sortie in-toto et paquet du vérificateur publiable (§ 7) | Nous, puis licence Soso |
| 5 | Exécution au point d'effet : un exemple où le prestataire vérifie la consommation du permis, sinon la permission reste un contrôle après coup | Nous |
| 6 | Prix : aucun coût en euros mesuré, aucune grille de crédits pour cette offre | Soso, sur mesures |
| 7 | Installation pour un tiers (Compose existant, clés d'organisation, restauration) éprouvée par quelqu'un d'autre que nous | Codex3 |
| 8 | Relecture indépendante de cette démo et de ses critères | Codex2 |
| 9 | Cadre du pilote : conditions, données traitées, engagement, contact. Aucun contact externe sans accord | Soso |

Les origines données à Independence sont déclarées par le harnais, pas découvertes. Chez un client, elles devront
venir des clés et des sources réelles.
