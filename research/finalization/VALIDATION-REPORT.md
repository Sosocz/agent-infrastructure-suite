# Validation et utilité

[Protocole](FINALIZATION-PLAN.md) · [pilote initial](pairs.json) · [répétition après regroupement SQL](review-pairs.json) · [programme](pilot.py). 120 paires initiales et 30 supplémentaires Verify. Les 50 cas Verify sont des variations synthétiques et ne satisfont pas le jalon de 50 missions terrain. Entrées communes, ordre des bras randomisé, graine 7216. Le premier appel peut inclure les imports. Les temps ne couvrent que les chemins appelés.

| Produit | Cas | Accords AIS | Accords témoin | Médiane AIS µs | Médiane témoin µs | Médiane Δ apparié µs | Q1–Q3 de Δ µs |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| verify | 50 | 50 | 50 | 37.5 | 2.5 | 34.8 | 29.5–61.2 |
| audit | 20 | 20 | 19 | 776.5 | 58.3 | 712.5 | 541.1–771.7 |
| transfer | 20 | 16 | 16 | 160.8 | 5.7 | 154.9 | 150.5–162.1 |
| independence | 20 | 20 | 19 | 26.3 | 3.7 | 22.5 | 21.8–23.7 |
| topology | 20 | 20 | 16 | 2010.7 | 88.7 | 1917.8 | 1031.0–2368.5 |
| sync | 20 | 20 | 20 | 14803.8 | 9822.6 | 4364.8 | 3969.4–5643.5 |

Δ = temps AIS moins temps témoin. Accord désigne une correspondance à la valeur de l’oracle. Pour Topology, une absence de plan peut correspondre à un délai impossible sans en prouver l’impossibilité.

- Verify. Contrôle exhaustif de 12 empreintes contre dictionnaire local. Zéro faux accord ou faux rejet dans les deux bras. Le test porte sur Coverage et le rapprochement des empreintes. La frontière transactionnelle est testée séparément dans test_verify_runtime.
- Audit. 1 597 lectures AIS contre 1 676 pour un regard hypergéométrique exact avec repli exhaustif et 2 000 pour le contrôle intégral. Le témoin accepte à tort le lot 13, AIS refuse. Aucun faux rejet dans ces vingt lots. Les lots sont groupés ou dispersés. Une erreur observée ne permet pas de déduire le niveau de risque réel.
- Transfer. Sur quatre DAG incomplets, les deux méthodes autorisent à tort trois descendants chacune par cas, soit douze réemplois indus par bras. Aucun recalcul superflu dans ces cas. Le témoin utilise empreintes préétablies, DAG et autorisations. Le pilote ne chronomètre pas Git. Le contrôle ultérieur Packet.consume rejette une divergence observée ou une preuve inconnue. Ce test supplémentaire ne remplace pas un corpus indépendant.
- Independence. L’heuristique retient trois preuves au lieu de quatre au cas 13. AIS égale le maximum des vingt petits graphes déclarés.
- Topology. Sept délais impossibles prouvés par le solveur, sept abstentions du témoin. Sur les treize cas faisables, le témoin manque deux coûts minimaux et deux départages sur la durée. Toutes les valeurs de coût sont synthétiques.
- Sync. Le registre transactionnel PostgreSQL conditionnel et le moteur refusent les dix epochs incorrects et acceptent les dix valides. Une transaction de réservation et une de renouvellement par paire et par bras. Les courses concurrentes sont mesurées à part.

## Observations antérieures et limites

[T70](../commercial/t70/README.md) mesure les compteurs d’un modèle local sur trois paires Transfer. Entrée et sortie passent de 375 + 60 à 307 + 86 tokens, soit 42 économisés au total. Trois propositions dangereuses ont été filtrées côté AIS. [T43](../validation/team_live.md) rapporte 37 acquittements, médiane 20,649 s. Un acquittement ne prouve pas une compréhension. Aucun gain humain ou financier mesuré sur ces 150 paires. Tokens, euros et temps humain indisponibles restent inconnus. Le comparateur est plus rapide en médiane sur les six cas d’usage. Le bénéfice net reste à mesurer.

## T72-C3 · 16 décembre · mesures complémentaires

Le pilote initial reste inchangé. Les [12 paires locales](c3/paired.jsonl) utilisent un processus producteur distinct par paire. Il indexe deux documents AIS puis s’arrête avant l’agrégation. Un autre processus reprend le calcul via le SDK sur ASGI et PostgreSQL. Il s’agit d’un arrêt programmé, sur 12 paires chevauchantes. Aucun dossier client. Comparateur local par SHA-256, DAG et droits courants. Même entrée utile remise au modèle local ia-rapide-9b:latest, température 0, ordre tiré par paire, graine 7216.

| Parcours | Entrée Ollama | Sortie Ollama | Sommes correctes | Capture + reprise médiane | Total médian avec processus et inférence |
|---|---:|---:|---:|---:|---:|
| Classique | 1 026 | 118 | 12/12 | 18,19 ms | 518,86 ms |
| Transfer | 1 026 | 118 | 12/12 | 124,83 ms | 607,94 ms |

Le premier chargement du modèle a touché Transfer, maximum de 10,16 s pour cet appel. Temps cumulés reconstitués, 6,292 s contre 18,320 s, en imputant le travail initial commun à chaque parcours. Aucune économie de tokens observée. Le modèle additionne des compteurs. Il ne décide pas des droits. Le filtre précède toute transmission.

Les 30 lignes suivantes du même fichier sont des fixtures, cinq par condition, sans modèle. Aucun libellé de scénario transmis à la décision. Oracle fixé dans le banc par l’auteur, sans double aveugle externe. Le témoin lit le DAG déclaré. Le runner AIS possède aussi une trace indépendante de la déclaration. Le témoin accepte cinq agrégats dont un arc était masqué et cinq sans couverture suffisante. Ces cinq derniers sont des réemplois sans justification, pas des erreurs de contenu établies. Transfer omet les dix et conserve toutes les branches attendues. Aucune omission injustifiée dans les deux bras. Cette différence mesure la provenance supplémentaire. [Le précédent test](witnesses.json) conserve cinq acceptations quand une source incomplète se dit fiable. Aucune garantie générale sur les dépendances implicites.

## Comparaisons opérationnelles locales

[Procédure](c3/operations.py) et [80 paires](c3/operations.json). Entrées communes, ordre randomisé. Deux ZIP historiques contrôlés au préalable, 137 fichiers. Les défauts injectés en mémoire et les masquages restent synthétiques.

| Contrôle | AIS | Témoin | Interprétation |
|---|---|---|---|
| Verify | 20/20, 3,840 ms | 20/20, 3,675 ms | Huit fichiers par groupe. Dix modifications contrôlées. Même contrôle d’empreintes, Coverage en plus chez AIS. Aucune mission terrain supplémentaire. |
| Audit | 19/20, 1 532 lectures, 39,32 ms | 19/20, 1 730 lectures, 40,41 ms | Populations de 100, tolérance 10, risque 5 %, lots groupés et dispersés. Même faux accord sur le lot 8 à 11 défauts. L’inspection exhaustive aurait lu 2 000 objets. |
| Independence | 20/20, 27,6 µs | 20/20, 5,2 µs | Sous-ensembles de six reprises. Origines documentaires déclarées, ajout du runner commun une fois sur deux. Inconnues masquées de façon contrôlée. Glouton et moteur comparés à l’énumération. |
| Topology | 20/20 optima, 4,385 ms | 16/20, 2,110 ms | Quatre vérifications ZIP, deux lecteurs capables de traiter une tâche chacun. 16 affectations possibles. Temps d’occupation médian mesuré sur cinq lectures par option, en µs. Coût et durée prédits égaux par option. |

Sur Topology, le témoin est best_hint. Planification médiane 2,433 ms pour CP-SAT et 0,113 ms pour le témoin. Exécution mesurée séparément sur deux threads, médianes 1,991 et 2,005 ms. **20 dépassements de délai sur 20 par bras**, même hors planification. Les médianes isolées sous-estiment le coût des files et de la contention. Aucune promesse de délai réel. Le scénario de latence prédit est délibérément serré. Le coût en microsecondes n’est pas monétaire.

[Sync](c3/races.jsonl) couvre 20 groupes de deux travailleurs. Chaque groupe traite la même empreinte par trois méthodes. Un seul calcul et un reçu conforme par bras et par groupe. Le témoin coord utilise un répertoire créé exclusivement et des fichiers. Le registre transactionnel utilise PostgreSQL et un insert conditionnel. Sync ajoute l’API, les droits, la réservation, la boîte, l’acquittement et la relecture du curseur. Les deux témoins simples n’offrent pas le même cycle de bail. Aucun doublon évité par rapport à ces témoins. Compréhension humaine non observée.

## Relectures et limites

[Régression](c3/regression.xml) de 74 cas, [contre-revue](c3/cross.xml), [tests Git](c3/git.xml), [signature Python et Node](c3/certificates.xml), [client natif](c3/native.xml). Les suites se recouvrent. La suite historique [427](validated.xml) et le [passage collectif C1](../validation/t72-c1/final-tests.log) de 480 cas sont deux instantanés distincts. Détail des protocoles dans [c3/README](c3/README.md).
