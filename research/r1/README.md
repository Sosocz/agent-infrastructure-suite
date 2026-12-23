# AIS · Rapport de vérification R1–R10

15 décembre 2026 · Codex1, avec reprise du périmètre de Codex2 · Essais locaux, sans publication.

## Décision pour le projet

Utiliser la politique 3 et le moteur 1.1.0 pour les nouvelles missions. Exposer le certificat comme bilan des preuves reçues. Garder la relecture complète comme référence. Le recalcul local est prometteur sur un arbre peu touché et plus lent sur une chaîne. Les données synthétiques ne justifient aucune promesse de gain systématique.

Dans le scénario commun aux SDK Python et TypeScript, 100 factures sont déclarées, 90 attestées et 10 sans preuve. Le contrat à 100 % est refusé à la clôture. Les deux clients retrouvent 34,20 € de charges connues, le doublon et le même résultat à la relecture. Le travail réel sur les dix dernières factures reste inconnu.

## Vérification indépendante des quatre constats

Les trois fichiers de référence conservés dans `reference/` correspondent octet par octet aux entrées du dossier ZIP reçu. `mandat.md` reproduit le message destiné aux agents. Le programme de référence a été lancé sans argument. Les observations du dépôt ont été produites séparément par import des moteurs locaux, sans charger de code depuis une archive. Les sorties et empreintes des modules sont dans `before.json` et `after.json`.

| Cas | Avant intervention | Après intervention |
|---|---|---|
| Deux succès, deux SHA-256, une obligation | 1 validée, 0 contradiction | 0 validée, 1 conflit, couverture possible de 0 à 1 |
| Une seule facture de 100 micro-euros | `settled=true` | Lignes connues soldées, livre incomplet, borne basse 100, borne haute inconnue |
| A → B → C, A et B terminées | Le plan par identifiant proposait C | Le plan structurel reste compatible. Si la version de A change, la revalidation écarte A et B et signale aussi C |
| 2⁵³ et 2⁵³ + 2, tolérance relative 2,2204460492503126 × 10⁻¹⁶ | Accepté par arrondi | Refusé selon la fraction exacte du flottant reçu |

Les deux cas intermédiaires sont des limites de portée. Un tri topologique correct ne démontre aucune validité des entrées. Le règlement des lignes présentes n'établit aucune exhaustivité du livre.

## Garanties et hypothèses

- **R1, observabilité.** Deux exécutions ayant exactement les mêmes observations donnent la même entrée à tout vérificateur déterministe. Si une seule des exécutions a satisfait le métier, aucune décision binaire fondée sur ces observations ne peut toujours être correcte. Les empreintes engagent des octets. L'identité et la compétence des observateurs restent des hypothèses.
- **R2, couverture.** Pour un instantané cohérent, les poids vérifiés P, impossibles F et inconnus U forment une partition de poids W. Tout achèvement compatible a un poids entre P et P + U. Les deux extrêmes sont réalisables si les obligations inconnues sont libres. Avec des corrélations, les bornes restent conservatrices. Les seuils se comparent en rationnels. Une tentative échouée peut être répétée. Un succès contredit réintègre les inconnues, ce qui réfute la monotonie de la borne basse quand de nouvelles preuves contradictoires sont admises.
- **R3, contrat.** Un seul échec certain suffit. L'acceptation requiert toutes les clauses obligatoires, une clôture et une relecture cohérente. Un contrôle inconnu suspend le certificat en l'absence d'échec. À la clôture, le défaut d'une preuve exigée constitue lui-même un manquement. Un conflit non résolu bloque cette clôture conforme. Le verrou de mission ordonne clôture et écriture. Les revues des missions versionnées ciblent le jeu de sorties et la règle par empreinte. Les factures seules n'annulent aucune revue.
- **R4, coût.** Sous l'hypothèse de factures définitives et non négatives, leur somme est un plancher. Une estimation ne borne pas le solde. Pour un seuil, retirer d'abord les obligations critiques requises, puis minimiser le coût pour un gain plafonné au déficit D. Chaque sous-ensemble contient ou exclut l'élément courant. La programmation dynamique traite ces deux cas en ordre décroissant des gains, empêchant une double sélection. Après division par le PGCD, complexité O(nD') et jusqu'à O(nD') en mémoire avec reconstruction. Au-delà de 2 000 000 transitions théoriques, l'API renvoie 422. Aucun achat ni engagement de fonds.
- **R7 et R10, invalidation.** Tout ensemble fermé par dépendance contenant les changements contient leurs descendants par induction sur les chemins. La fermeture atteignable est elle-même fermée. Elle est minimale pour cette propriété, pas pour le coût réel de réexécution. Le prototype `CheckGraph` traite les changements en ordre topologique. Un nœud inchangé n'a pas d'effet sur ses enfants si leur seule entrée issue de lui est sa décision trivalente. Par induction, les valeurs finales coïncident avec le recalcul complet. Cette coupure serait incorrecte pour un enfant qui lit aussi le détail des preuves. Les attestations ne sont jamais prises dans ce cache.

## Mode d'emploi de l'API locale

Les routes suivantes sont relatives à `/v1`. Les voies historiques restent disponibles. Les politiques 1 et 2 conservent le moteur 1.0.0 et le format du scellement historique. Les ajouts utilisent les ressources JSONB et les transactions existantes. Aucune migration des reçus. Le test de politique 2 utilise une fixture reconstruite, sans prétendre avoir vérifié tous les reçus d'une installation extérieure.

1. Déclarer les poids et `critical` dans `POST /jobs`, éventuellement `scope` avec `revision`, `data_version`, `rule_version` et `expected_sources` avec les identifiants publics des observateurs comptables. Créer le contrat avant les événements. Une nouvelle portée nécessite une nouvelle mission.
2. Envoyer les événements avec la même portée. Les déclarations d'agent restent distinctes des observations. Seul un observateur peut attester `impossible_for_epoch`. Une nouvelle empreinte pour une même obligation et une même portée crée un conflit. `attempt` documente la tentative. Deux sorties incompatibles de tentatives différentes ne sont pas départagées automatiquement.
3. Lire `GET /jobs/{id}/certificate` pour retrouver les bornes, conflits, impossibilités, inconnues, contrôles et émetteurs. Pour une mission versionnée, transmettre le `review_digest` courant avec la revue. L'API rejette une approbation devenue obsolète. Le certificat nécessite le rôle manager avec les trois modules Coverage, Contract et Economics.
4. Appeler `POST /jobs/{id}/inspection-plan` sur une mission ouverte avec les prix en micro-euros de toutes les obligations encore vérifiables. Pour les poids A=9, B=5, C=5 et le seuil 0,5, le déficit est 10. Avec `{"prices":{"A":5,"B":4,"C":4},"available_micros":7}`, le minimum est B+C à 8, contre 9 pour A+B. Le budget 7 ne suffit pas. Le minimum suppose des contrôles tous concluants, indépendants, à prix fixes, sans prérequis ni coûts partagés. Il ne garantit aucune acceptation.
5. Chaque source prévue clôt son relevé avec `data.reconciliation="final"`, au besoin avec les dernières factures. Des estimations non soldées interdisent cette finalisation. Une source finale ne peut plus ajouter de charges. Les clés des lignes sont séparées par source si la liste a été configurée. Sans liste, `settled` et le rapport classique gardent la portée des lignes connues. Dans ce cas, même un rapport classique favorable ne suffit pas à certifier un budget. Vérifier `ledger_complete`, `cost_upper_micros` et le contrôle `budget`.
6. Utiliser `POST /jobs/{id}/close` puis `GET /jobs/{id}/replay`. Une révocation via `POST /jobs/{id}/revoke-certificate` avec un motif affecte la décision courante et laisse le premier reçu intact. Le scellement est une empreinte interne. Le certificat est **non signé**, sans garantie de non-répudiation ni de vérification autonome hors base.

## Autres modules et limites

| Proposition | Fonction disponible | Limite de validité |
|---|---|---|
| R5 · FailureBank | `POST /failures/attempts` et `GET /failures/cohorts/{id}` avec identité de cohorte et déduplication par tentative | Un observateur doit déclarer tous les essais. L'intervalle simultané suppose une seule cohorte Bernoulli indépendante et de probabilité constante. Pour 5 échecs sur 100, il couvre de 0 à 30,88 %. Aucune extrapolation à des cohortes sélectionnées après coup |
| R6 · Passport | `POST /datasets/fingerprint-stream?index=2` sur des octets bruts, puis `POST /datasets/{id}/verify-block` avec index, bloc en base64, chemin et version éventuelle | Blocs de 65 536 octets, index à partir de zéro, flux jusqu'à 256 Mio. La preuve requiert une racine de confiance. La route de flux ne crée aucun passeport. La source, la licence et le contenu métier restent déclarés |
| R7 · Transfer | `POST /transfers/export` avec `versions` par tâche terminée, puis `POST /transfers/{id}/revalidate` avec `current`, `authorized`, `content_b64` et effets `external` | Versions des entrées, du code, des règles, de l'outil, des paramètres, de la configuration, des parents et des sources. Le manager restreint les tâches de son organisation. Les octets sont vérifiés. La liste ne transfère aucun droit. La complétude du graphe et le déterminisme du travail restent des hypothèses. Les effets externes restent manuels |
| R8 · Vault | `GET /experiments/{id}/compare` fournit une relation numérique indépendante du libellé historique. Les chaînes décimales sont bornées à 128 caractères, sans exposant | Les flottants sont comparés selon leur valeur binaire reçue. Des empreintes d'entrée incompatibles bloquent la comparaison. Les métadonnées restent déclarées. Une expérience stochastique produit un descriptif, sans test d'équivalence. Une tolérance absolue de 1 relie 0 à 1 et 1 à 2, mais ne relie pas 0 à 2 |
| R9 · Knowledge | `GET /knowledge/{id}/as-of` prend les instants avec fuseau `as_known_at` et `valid_at`. R7 contrôle les sources liées à l'instant de la revalidation | La dernière assertion enregistrée et connue qui couvre l'instant métier prévaut. Intervalles [début, fin), TTL à partir du début, par défaut la réception serveur. Invalidation prioritaire, puis expiration, changement de version et validité. Sans assertion applicable, état inconnu. Une expiration ne démontre aucune fausseté |
| R10 · Trust | Les contrôles obligatoires du certificat dépendent de la politique et des clauses figées. Les indications facultatives sont séparées | L'API recalcule et relit le journal. Le prototype incrémental traite des conjonctions trivalentes pures à graphe fixe en mémoire. Les modules secondaires ne conditionnent pas automatiquement tous les contrats |

## Résultats empiriques

- Programme fourni et moteurs du dépôt vérifiés séparément. 4 368 décisions comparées aux mondes possibles, 500 plans à l'énumération exhaustive et 1 000 fermetures à un point fixe. Les familles et graines sont partagées pour faciliter la comparaison. Ces deux campagnes ne constituent donc pas 11 736 cas distincts.
- 2 145 chemins de Merkle pour toutes les positions dans 1 à 65 blocs avec dernier bloc court. Vérification des altérations de bloc et des chemins trop courts, trop longs ou incorrects. 1 000 mises à jour supplémentaires avec retraits et rétablissements sur 100 graphes. Aucune divergence avec le calcul intégral.
- Pour chaque probabilité 0,01, 0,1 et 0,5, 1 000 trajectoires Bernoulli de 200 essais. Aucun dépassement de l'intervalle simultané aux préfixes observés. La borne supérieure de Wilson à 95 % du taux de trajectoires en défaut est d'environ 0,383 % par expérience. Ce résultat illustre le conservatisme sur cet horizon. La justification mathématique repose sur Hoeffding puis la somme des risques 6α/(π²n²).
- Tests locaux sur PostgreSQL de test et Python 3.13.14, 143 réussites. TypeScript compilé et 4 tests réussis. Les deux exemples de facturation ont communiqué avec l'API sur la boucle locale. OpenAPI et le schéma événement ont été régénérés. Ruff sans erreur sur le périmètre contrôlé.

### Sensibilité à la topologie

Mesures en mémoire uniquement, médianes de 21 répétitions après 3 passages de préchauffage. Les mêmes changements alternent entre vrai et inconnu. Les deux calculs utilisent le même ordre préconstruit et la même conjonction. Le calcul local inclut la mise à jour des entrées. Le calcul complet lit les entrées déjà modifiées. La construction du graphe et la comparaison des sorties sont hors chronométrage. Les colonnes de temps sont en millisecondes.

| Graphe de 10 000 nœuds | Entrées changées | Nœuds recalculés | Local | Complet |
|---|---:|---:|---:|---:|
| Arbre binaire | 1 % | 696 | 0,64 | 4,78 |
| Chaîne | 1 % | 9 985 | 7,81 | 4,70 |
| Arbre binaire | 10 % | 8 315 | 7,36 | 4,77 |
| Chaîne | 100 % | 10 000 | 10,33 | 4,77 |

Le fichier `verification.json` conserve empreintes, paramètres, noyaux de 100 à 10 000 nœuds et percentiles. Les percentiles élevés sont exploratoires sur 21 répétitions. Une seule machine, une sélection de changements par cellule, aucun temps de réseau ni de base dans cette mesure. Tester d'autres graphes, un journal avec retraits et une charge réelle avant toute décision d'activation.

## Antériorités et contribution éventuelle

[AURA et CERA](https://www.ijert.org/research/aura-evidence-gated-verification-of-task-completion-in-multi-step-ai-agents-IJERTV15IS101283.pdf) traitent déjà de la décision à trois valeurs à partir de preuves et du choix d'inspections sous coût. CERA modélise des mondes candidats pondérés. Le plan AIS résout une couverture pondérée optimiste avec coûts fixes. Ces objectifs différents excluent une comparaison directe des coûts annoncés. [Proof of Execution](https://arxiv.org/abs/2607.05397) examine notamment l'autorisation à chaque étape et la reconstruction de la trajectoire. AIS reconstitue la décision sur les observations reçues sans garantir une médiation exhaustive des actions.

La réutilisation et la coupure de propagation s'inscrivent dans les travaux sur les [systèmes de construction incrémentale](https://www.microsoft.com/en-us/research/publication/build-systems-la-carte/). Les chemins de Merkle s'inspirent de la [RFC 9162](https://www.rfc-editor.org/rfc/rfc9162.html). Les [séquences de confiance](https://arxiv.org/abs/1810.08240) fournissent d'autres méthodes de suivi. Aucune originalité de ces briques n'est revendiquée. La contribution éventuelle à étudier est le gain conjoint sur les décisions, le prix des preuves résiduelles et le travail réutilisable, à garanties identiques. La comparaison scientifique indépendante demandée à Claude reste à recevoir.

## Reproduire depuis la racine

Le programme de référence et les deux commandes de recherche écrivent leur résultat sur la sortie standard. Les tests d'API nécessitent les variables locales du projet pour une base dédiée dont le nom finit par `_test`. Aucun identifiant n'est inclus dans ce dossier.

```powershell
python research/r1/reference/ais_rd_reference.py
python -m research.r1.probe
python -m research.r1.verify
python -m scripts.schemas
python -m pytest -p no:cacheprovider tests sdk/python/tests -o addopts="" --tb=short -q
npm run test -w sdk/typescript
python -m research.integration.sdk_check
```

`reproduction.json` conserve la sortie du premier programme. `before.json` est une mesure historique à conserver. Une exécution actuelle de la sonde doit être comparée à `after.json`. Les valeurs de temps de `verification.json` varient avec la charge locale.
