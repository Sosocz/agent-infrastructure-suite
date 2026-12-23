# Exigences et preuves · T72-C3

Le [registre de 31 capacités](CAPABILITY-MATRIX.json) associe chaque fonction à ses sources, hypothèses, limites, interfaces, tests et suite attendue. Les états décrivent la disponibilité locale. Ils ne constituent pas une approbation commerciale. Les huit API historiques restent compatibles. Les six offres sont utilisables séparément. Aucun service supplémentaire.

| Exigence | Contrat vérifié ou limite | Preuve |
|---|---|---|
| Verify | Réservation avant I/O, refus, preuve et réconciliation distincte. Observation seule hors coopération | [Fournisseur](c3/provider.xml), [tests intégrés](c3/regression.xml) |
| Audit | Risque stratifié, tirage et arrêts sous hypothèses. Alias de population non résolus | [C2](../validation/t72-c2/report.md), [relecture](c3/cross.xml) |
| Transfer | Preuve de lecture, ancrages et droits courants, reprise de branches indépendantes | [Client](c3/test_runner.py), [corpus](c3/paired.jsonl) |
| Sync | Epoch, rejeu, verrouillage des journaux, rotation sur identités jetables, reprise | [Régression](c3/regression.xml), [courses](c3/races.jsonl) |
| Independence | Disjonction documentaire, origines inconnues, optimalité sur petite taille | [Comparaison](c3/operations.json), [limites](MATHEMATICAL-GUARANTEES.md) |
| Topology | Optimum sous contraintes déclarées. Délais réels non garantis | [Mesures](VALIDATION-REPORT.md) |
| API, SDK, MCP, OAuth | Portées, tenant et labels. Deux scénarios de transport, profil privé, v2 isolé | [C1](../validation/t72-c1/report.md), [natif](c3/native.xml) |
| Infra, portabilité | Restauration et Compose de C1, révision 0008. Licences ouvertes | [Contrôle](c3/control.json), [archives](c3/archives.json) |
| Comptabilité | Horloge commune PG, période UTC, quota et rejeu. Aucun débit réel | [Tests C1 et C2](c3/regression.xml) |
| Gouvernance | Rôles séparés, C1 décide. Supervisor suspendu. Aucune action externe | [Journal](../../coord/codex3.md) |

## Traçabilité de reprise

T59 à T62, [relecture historique](../validation/c1-c3-review.md) et contrôles de capture, annuaire, JWT, sélection et archives. T63 à T67, [T65](../validation/t65.md), [T66](../validation/t66.md), [T67](../validation/t67.md) et reprise de Compose par C1. T68, attribution native par C2. T69, pause. T70, seul lot déjà reviewed parmi T59 à T71 au relevé initial. T71, [critères](../validation/t71.md) et résultats complémentaires. Le registre vivant prévaut sur tasks.json. C3 n’attribue aucun verdict de reviewer avec sa clé agent.
