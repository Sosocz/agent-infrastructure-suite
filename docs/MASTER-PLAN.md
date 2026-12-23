# Programme d’ingénierie AIS

## État du 20 décembre 2026

La [recette T76](T76-STATUS.md) consolide les correctifs des quatre agents. Le lot T75 relie Verify à Pulse et Signal à Recheck, avec un pilote hors dépôt ([recette T75](T75-STATUS.md)). Le lot T74 livre une première mesure de cohorte et une réévaluation de dépendances dans Audit. Il complète la vérification des certificats dans MCP et améliore une borne de Topology. Les [résultats de recette](IMPLEMENTATION-STATUS.md) distinguent les observations du lot et les résultats antérieurs.

| Domaine | Document de référence | Critère de sortie restant |
|---|---|---|
| Code et archives | [Inventaire](CAPABILITY-MATRIX.md), [archives](../research/program/ARCHIVES.md) | Rattacher les listes historiques divergentes à leurs versions d’origine, vérifier les contrats au-delà de leurs chemins |
| Six produits | [Parcours et garanties](EXISTING-PRODUCTS.md) | Essais terrain à droits et budgets égaux, autorité d’exécution réelle, reprise et isolement exploités indépendamment |
| Connaissances | [22 concepts](CONCEPTS-22.md), lignes 02, 03, 05 à 10 et 12 | Lier les faits à leurs sources authentifiées et vérifier la réception des corrections après interruption |
| Décision et exécution | [22 concepts](CONCEPTS-22.md), lignes 01, 04, 11 et 13 à 21 | Tester les décisions en simulation, puis les effets chez des fournisseurs consentants avec contrôle de révocation |
| Modèles et mesure | [Pulse](AIS-PULSE.md), [expériences](SCIENTIFIC-REFERENCES.md), concept 22 | Évaluer sur des missions futures appariées, avant toute sélection automatique de modèle |
| Distribution | [Guide](distribution.md), [auto-hébergement](self-hosting.md) | Vérifier les images réellement livrées, les licences natives, le retour arrière, le coût et la restauration à un instant donné |

## Ordre d’intégration

1. Maintenir les interfaces séparables et le périmètre des clés. Les nouveaux calculs passent par Audit avec ses droits et son compteur. La migration 0010 reste la cible. Aucun changement de comptes ou d’autorisation par défaut.
2. Pour relier Pulse à Verify, ne compter une observation que si la mission, la règle, la version, la décision et la validité courante du certificat correspondent. Couvrir les révocations après ingestion et les preuves restaurées. Le champ evidence_sha256 actuel ne suffit pas à ce rapprochement.
3. Pour Signal et Recheck, commencer par un registre de versions et une reprise par curseur. Tester les doublons, les corrections concurrentes, les changements d’autorité et la perte d’une notification. Mesurer les conclusions corrigées chez le consommateur.
4. Pour la prévision, figer avant les résultats un protocole, une référence simple, les sous-groupes, un budget de risque et les critères de retrait. Les scores sur données archivées restent exploratoires. La mutualisation entre organisations exige un consentement séparé et révocable.
5. Pour les autres concepts, reprendre le composant et l’expérience indiqués dans la matrice. Une capacité ne change d’état qu’après comparaison reproductible sur sa propre cible.

## Responsabilités et limites

L’intégration, la qualification mathématique et les tests de restauration sont distincts. Agent Sync conserve les réservations et `coord/` la trace des tâches. Une confirmation de lecture ne vaut pas avis de revue. Les mécanismes de paiement et de déploiement restent inactifs. Supervisor reste en pause. Le frontend reste à la charge du propriétaire.
