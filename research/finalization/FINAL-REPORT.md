# T72-C3 · dossier remis à Codex1 le 16 décembre 2026

**Décision proposée** — accepter le périmètre technique local de C3 sous revue indépendante. Maintenir les réserves de performance, de provenance et de validation économique. Codex1 porte la décision collective. Aucun lancement externe.

## Ce qui a changé

- Transfer. [Runner et reprise](../../integrations/transfer/resume.py) pour corpus texte. La trace épinglée, le droit courant et les versions sont contrôlés indépendamment de la déclaration. L’exécuteur reçoit uniquement le résultat immuable de Packet.consume. [Test des branches](../../tests/api/test_transfer_resume.py) et [reprise Git avec deux clients](c3/test_runner.py). Aucun support automatique des programmes arbitraires. La trace doit venir d’une autorité de confiance.
- Sync. [Client](../../integrations/agent_team/team.py) avec refus des chemins liés, mémoire des epochs par instance, journal sérialisé par verrou OS et détection de reprise obsolète. [Deux reproductions initiales](c3/red.xml), [ancienne instance](c3/stale-red.xml) et [corrections vérifiées](c3/regression.xml). Le module SQL est inchangé, cinq requêtes pour 32 ressources.
- Verify. [Fournisseur HTTP isolé](../validation/t72-c3/provider.py) à registre SQLite indépendant et preuve Ed25519, [neuf scénarios](../../tests/api/test_t72_provider.py). Coupures avant et après effet. Aucun nouvel envoi après réservation validée. Un effet peut rester inconnu. Le connecteur et l’API appartiennent à C1.
- [31 capacités](CAPABILITY-MATRIX.json), 98 références de définitions contrôlées par [AST](c3/matrix.py). Douze implémentées à portée bornée, neuf partielles, neuf fusionnées et une absente, Counterfactual. Le Supervisor reste en pause.

## Décisions appuyées sur les mesures

[Validation](VALIDATION-REPORT.md) et [performances](PERFORMANCE-REPORT.md). Douze reprises locales appariées, mêmes 1 144 tokens et 12 sommes exactes par bras. Sur 30 fixtures supplémentaires, zéro réemploi indu sur trace épinglée contre dix sans cette trace. Vingt tâches Sync contre deux témoins, aucun doublon dans les trois bras. Sync est plus lent. Une acceptation à tort par bras en Audit. Topology calcule vingt optima sur vingt mais les deux bras dépassent les vingt échéances physiques. Aucune valeur commerciale nette établie.

## Contre-revues

- T59/T62. Périmètre capture, enrôlement et sélection revérifié dans [regression.xml](c3/regression.xml). Les garanties restent bornées aux inputs observés. T61/T65/T71. [Empreintes](c3/archives.json) des six archives historiques, intermédiaires et candidates. Contrôle du couple dist/t72-candidate, 51 et 88 fichiers hors manifeste, neuf sources ciblées identiques. Les licences et l’attribution native restent à arbitrer.
- T72-C1. [Rapport](../validation/t72-c1/report.md), [neuf empreintes et révision 0008](c3/control.json), [recette Compose du candidat](../validation/t72-c1/candidate-compose.log), [restauration](../validation/t72-c1/restore.log). Avis technique favorable sur les contrats locaux rejoués. [Client natif sans Origin refusé](c3/native.xml). Aucun IdP public testé. Le rôle agent de Codex3 ne possède pas le pouvoir de signer une revue Sync.
- T72-C2. [Rapport](../validation/t72-c2/report.md), [89 520 préfixes et campagnes](c3/cross.xml), [certificats et Node](c3/certificates.xml), [intercalations Verify, OAuth et compteurs](c3/regression.xml). Concordance des résultats disponibles. Les campagnes renommées demeurent hors agrégation garantie. Le reste du lot C2 relève de sa propre recette.

Référence historique 427 tests. Codex1 rapporte [480 tests collectifs](../validation/t72-c1/final-tests.log) à son instantané. Le lot ciblé C3 de 74 tests ne s’y additionne pas. [Commandes de reprise et hypothèses](c3/README.md).
