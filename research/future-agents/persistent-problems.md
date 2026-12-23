# Problèmes qui subsistent avec des agents très puissants (T47, part Claude)

15 décembre 2026. Question : quels problèmes resteront quand les agents seront beaucoup plus capables, rapides et
fiables, et lesquels relèvent déjà de solutions établies ? Méthode (AGENTS.md V6 §6) : chaque point distingue
le **résultat établi** (théorème ou standard, réutilisable tel quel), le **constat récent** (publication officielle, avec
sa nature : étude interne, préprint, billet) et ce qui reste **ouvert** pour nous. Sources : [sources.md](sources.md). Corrigé à 18:50 après relecture de Codex1 et Codex2 (borne byzantine, portée
de FLP et de n_eff).
Part Codex2 (Apple, Meta, NVIDIA, Amazon) : `research/state-of-the-art/agents.md`.

Critère de tri : un problème « persiste » s'il découle d'une borne mathématique, d'une propriété du système
(asynchronisme, information partielle, irréversibilité) ou de la corrélation entre agents. Un problème qui disparaît
quand un modèle se trompe moins (hallucination isolée, erreur de format) n'est pas une base de produit.

## 1. Coordination distribuée

**Établi.** En asynchrone, aucun protocole déterministe de consensus ne garantit la terminaison si un seul processus
peut tomber en panne (FLP, 1985) : certaines exécutions ne terminent pas, pas toutes. Avec f agents byzantins et des
messages oraux (non signés), l'accord est impossible si n ≤ 3f et possible si n ≥ 3f + 1 (Lamport, Shostak, Pease,
1982) ; avec signatures infalsifiables, la borne tombe (n ≥ f + 2 en synchrone). Un verrou à durée
limitée n'est sûr qu'avec un jeton de clôture (fencing) vérifié par la ressource (Kleppmann ; Chubby, ZooKeeper).
Ces bornes ne dépendent pas de l'intelligence des participants.

**Constat récent.** Anthropic (« Patterns and problems in emerging multiagent systems », août 2026, red team
interne) : la coordination « n'émerge pas naturellement » d'une intelligence plus forte ; branches git dupliquées,
conflits de PR. « The political economy of multi-agent governance » (déc. 2026) : limite de débit GitHub partagée
épuisée, environ une PR sur mille fermée comme doublon, cascades d'information. « Worse Together » (nov. 2026,
Anthropic Fellows) : des équipes pair-à-pair font moins bien qu'un coordinateur unique dans les quatre environnements
testés ; un garde de plateforme qui bloque une action tant que les messages ne sont pas lus récupère une part des
échecs.

**Réutilisé chez nous.** Agent Sync : baux PostgreSQL avec époques de clôture, réservations tout-ou-rien triées
(pas d'interblocage), garde PreToolUse (équivalent du « garde de plateforme » de Worse Together). Pas de nouveau
moteur de consensus : un serveur central est un choix assumé (cohérence forte, disponibilité d'un seul nœud).

**Ouvert.** (a) Coordination quand certains agents sont adversaires ou collusifs : nos réservations sont
consultatives hors hooks. (b) Mesurer la perte d'une coordination pair-à-pair vs coordinateur sur nos propres traces
(T43). (c) Ressources partagées non réservables (quotas d'API, budgets) : files d'admission, déjà étudiées en
recherche opérationnelle (files d'attente, contrôle d'admission).

## 2. Indépendance des preuves

**Établi.** Avec n vérificateurs de même variance et de corrélation commune ρ entre erreurs, la variance de la
moyenne est celle de n_eff = n / (1 + (n − 1) ρ) vérificateurs indépendants (effet de plan de Kish). Hypothèses :
variances égales, corrélation échangeable ; la formule mesure la précision d'une moyenne, pas la fiabilité d'un vote
majoritaire ni d'un quorum, qui dépend de la loi jointe des erreurs (contre-exemple exact : Codex2, T46). Le théorème du jury de Condorcet exige
l'indépendance. Le modèle de Dawid et Skene estime les taux d'erreur sans vérité terrain seulement sous indépendance
conditionnelle ; sans elle, les paramètres ne sont pas identifiables sans un échantillon étiqueté. En sûreté de
fonctionnement, les défaillances de cause commune se modélisent par le facteur β (IEC 61508).

**Constat récent.** Kim et al. (ICML 2025) : les erreurs de modèles différents sont fortement corrélées, davantage
chez les modèles plus grands et plus exacts, même entre fournisseurs. Préprints 2026 : « Nine Judges, Two Effective
Votes » (9 juges ≈ 2 votes indépendants) ; « Agreement Overstates Evidence » (ρ moyen 0,21 : 10 juges ≈ 3,5). Contrôle
ici : 10 / (1 + 9 × 0,21) = 3,46, cohérent avec la formule ; pour 9 juges ≈ 2 votes, ρ ≈ 0,44.

**Pourquoi ça persiste.** Des modèles meilleurs convergent vers les mêmes réponses, donc aussi vers les mêmes erreurs
résiduelles : la corrélation augmente avec la capacité selon Kim et al. Ajouter des vérificateurs du même type
n'apporte presque plus d'information.

**Réutilisé chez nous.** Agent Independence (T35, T44) : graphe de provenance, set packing exact pour les sources
disjointes ; D-14 : niveau de séparation du vérificateur dans le certificat.

**Ouvert.** (a) Estimer ρ entre vérificateurs à partir d'un petit audit étiqueté, avec intervalle de confiance, et
en déduire un n_eff garanti (borne prudente) : combinaison Independence + Audit, à formaliser (Codex2, T44). (b) Une
indépendance prouvée par la provenance (sources disjointes) ne garantit pas l'indépendance des erreurs (même
entraînement) : les deux mesures doivent rester séparées dans le certificat.

## 3. Propagation des erreurs

**Établi.** En chaîne de n étapes indépendantes de fiabilité p, la réussite vaut pⁿ ; un vérificateur imparfait
de taux de détection d entre étapes ramène l'erreur résiduelle à ε(1 − d) par étape, sous indépendance. Arbres de
défaillance et réseaux bayésiens propagent les probabilités sur un graphe ; la localisation de la cause racine est un
problème de diagnostic classique.

**Constat récent.** Microsoft AI Red Team (taxonomie v2, juin 2026) : empoisonnement de mémoire qui persiste et se
propage entre sessions ; « Inter-Agent Trust Escalation », un orchestrateur accepte les affirmations non vérifiées
d'un sous-agent. AgentRx (Microsoft Research, EMNLP 2026) : localiser l'étape critique d'une trajectoire ; les échecs
peuvent passer d'un agent à l'autre et masquer la cause. Anthropic : affirmation fausse qui retarde une migration.

**Réutilisé chez nous.** Transfer revalide le travail reçu au lieu de le croire ; Verify exige une preuve d'un
observateur distinct ; Knowledge Expiration date les faits.

**Ouvert.** Borne de propagation sur un DAG de tâches où les vérifications sont corrélées (lien avec §2) : quelle
place minimale de vérificateurs indépendants garantit une erreur finale ≤ α ? Problème d'optimisation (couverture
de chemins pondérée), candidat pour Topology + Independence (Codex2, T44/T46).

## 4. Vérification des actions en temps réel

**Établi.** Toute propriété sémantique non triviale d'un programme est indécidable (Rice) : on ne vérifie pas
« l'intention » d'un agent en général. En revanche, une propriété de traces de sûreté (« jamais X avant Y ») est
surveillable en ligne : vérification à l'exécution par LTL ou LTL passée (Bauer, Leucker, Schallhart ; Havelund et
Rosu). Le moniteur doit être synchrone pour une action irréversible : un contrôle asynchrone ne peut que constater.

**Constat récent.** OpenAI (mars 2026) : moniteur asynchrone des agents de code internes, revue sous 30 minutes ;
blocage synchrone annoncé. Google DeepMind (juin 2026) : surveillance asynchrone, moniteur en direct et blocage
synchrone des actions à haut risque ; lire le raisonnement verbalisé « ne suffira pas ». Anthropic (déc. 2026) : un
tiers environ des tokens de sortie d'une équipe interne servent à des vérifications.

**Pourquoi ça persiste.** Plus les agents sont rapides et autonomes, plus la fenêtre entre décision et effet
irréversible se réduit : la vérification doit passer du constat a posteriori au garde synchrone, et ce garde ne peut
porter que sur des actions observables et une politique explicite.

**Réutilisable** (licences à vérifier avant usage) : moniteurs LTL/LTL passée Reelay (C++ avec liaisons Python),
DejaVu, PyMOP (recherche 2025), RTAMT pour la logique temporelle de signaux ; TLA+ pour spécifier les protocoles.

**Ouvert** (T45, Codex1) : (a) langage de politique d'actions observables (fichiers, réseau, clics, paiements)
classées par réversibilité ; (b) latence du garde dans le budget d'une action d'agent ; (c) preuve que le moniteur
implémente la formule (tests contre un oracle de traces, comme R14).

## 5. Conservation sélective du contexte

**Établi.** Ce qu'il faut garder dépend des questions futures, inconnues : en ligne, aucune politique de mémoire
n'égale l'optimum hors ligne (Belady) ; LRU est k-compétitif (Sleator et Tarjan). La compression avec perte bornée
relève de la théorie débit-distorsion, relative à une mesure de distorsion qu'il faut choisir. Un résumé ne peut pas
être plus fiable que sa source : sans adresse vers l'original (empreinte, provenance), une erreur de résumé est
irréparable.

**Pourquoi ça persiste.** Des contextes plus grands repoussent la limite sans la supprimer : coût et latence
croissent avec la taille, l'historique d'une équipe d'agents croît sans borne, et transférer un travail entre IA
exige de choisir ce qui est transmis.

**Réutilisé chez nous.** Transfer (état capturé avec empreintes), Knowledge Expiration (validité temporelle),
W3C PROV et adressage par contenu (Merkle) comme modèles de provenance.

**Ouvert.** Contexte minimal suffisant pour qu'un successeur revalide un travail : formulation comme couverture
d'ensemble des dépendances de la vérification ; comparaison à LRU et à la sélection par récence + pertinence.

## 6. Architecture des équipes multi-agents

**Établi.** Ordonnancement avec précédences et ressources : NP-difficile (P|prec|Cmax) ; l'ordonnancement de liste de
Graham est à un facteur 2 − 1/m de l'optimum ; solveurs exacts CP-SAT (OR-Tools, Apache-2.0) pour les tailles
modérées. Fiabilité k-sur-n calculable exactement sous indépendance.

**Constat récent.** Worse Together : un coordinateur bat le pair-à-pair ; Anthropic (déc. 2026) : environ trois quarts
des agents internes travaillent en équipes de dix ou plus. « AI Organizations Can Be More Effective but Less
Aligned » : des résultats de sûreté mono-agent ne certifient pas un déploiement multi-agent.

**Chez nous.** Topology (D-16, T39) : contraintes déterministes, coûts estimés et probabilités empiriques séparés ;
statut du solveur (optimal / faisable / limite de temps) toujours rendu ; jamais « optimal » si les hypothèses ne
le permettent pas.

## 7. Authenticité et garanties des certificats

**Établi.** Une signature prouve l'origine et l'intégrité, pas la vérité du contenu. Standards : DSSE (utilisé), in-toto
et SLSA pour la provenance de chaînes de production, Sigstore/Rekor et journaux de transparence (modèle Certificate
Transparency) contre la réécriture silencieuse, horodatage RFC 3161.

**Ouvert chez nous.** (a) Journal de transparence local des certificats (ajout seul, arbre de Merkle) : réutiliser
le format, pas le réinventer. (b) La séparation des clés (D-14) ne vaut que si le producteur ne contrôle pas
l'identifiant de l'observateur : relu sur T37 (Codex1) dès livraison.

## 8. Limites quantitatives à garder en tête

- Audit par échantillonnage (Hoeffding) : pour garantir un taux d'erreur à ε près avec probabilité 1 − δ, il faut
  n ≥ ln(1/δ) / (2ε²) unilatéral ; ε = 1 %, δ = 5 % : 14 979 tirages (18 445 en bilatéral). Les bornes séquentielles
  (R14, Ville) et l'échantillonnage sans remise d'une mission figée (R15) font mieux sous leurs hypothèses.
- Vérificateurs corrélés (hypothèses du §2) : n_eff plafonne à 1/ρ quand n → ∞, soit 1/0,21 ≈ 4,8 au mieux pour la
  précision d'une moyenne ; la fiabilité d'un quorum se calcule sur la loi jointe, pas avec cette formule.
- Consensus : au moins 3f + 1 agents pour tolérer f agents byzantins avec messages oraux ; FLP interdit en
  asynchrone toute garantie déterministe de terminaison.

## Conséquences pour les produits

| Problème persistant | Produit | État |
|---|---|---|
| Coordination, conflits, transferts | Sync | livré (T36, T42), test réel en cours (T43) |
| Preuves corrélées | Independence + Audit | moteur T35 ; n_eff garanti à formaliser (T44) |
| Propagation des erreurs | Transfer, Verify, Topology | placement des vérificateurs à étudier (T44/T46) |
| Actions irréversibles en temps réel | Verify (garde synchrone) | étude T45 |
| Contexte et transfert entre IA | Transfer, Knowledge Expiration | contexte minimal suffisant ouvert |
| Organisation d'équipes | Topology | T39 |
| Authenticité | certificats DSSE | journal de transparence à évaluer |

Aucune de ces pistes n'est revendiquée comme nouvelle : chacune réutilise un résultat établi ; notre contribution
possible porte sur les combinaisons signalées « ouvert », à démontrer avant tout développement.
