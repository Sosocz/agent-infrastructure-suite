10. Le message à transmettre aux deux agents
ChatGPT prend désormais en charge la recherche scientifique indépendante, l'état de l'art, la conception mathématique et les propositions d'amélioration algorithmique.

Il a fourni un dossier R&D composé de :
- ais_rd_specification.md
- ais_rd_reference.py
- ais_rd_results.json
Lisez intégralement ces trois fichiers.

Le programme de référence a passé 4 368 vérifications de décision, 500 comparaisons d'optimisation exhaustive et 1 000 vérifications de graphes.

Codex1 : reproduis les résultats, vérifie les quatre défauts identifiés sur la version actuelle du projet, puis implémente progressivement les propositions R1–R10, en priorité Coverage, Contract et Economics.

Claude : vérifie indépendamment les démonstrations, cherche des contre-exemples, étudie les références scientifiques et compare notre approche aux recherches AURA/CERA et Proof of Execution.

Ne considérez aucune proposition de ChatGPT comme automatiquement correcte. Cherchez à les réfuter avant de les intégrer.

Exécutez le programme de référence avec :

python ais_rd_reference.py

Conservez les schémas, API et reçus historiques compatibles. Respectez AGENTS.md et les fichiers de coordination.

Documentez les résultats dans research/ et coord/. Distinguez les preuves mathématiques, les tests empiriques, les hypothèses et les contributions réellement originales.

Aucune mise en production ni publication sans mon autorisation.
Ma priorité scientifique est désormais de développer un moteur capable de déterminer ce qui est prouvé, ce qui reste incertain, combien coûterait la vérification restante et quelles parties du travail peuvent être réutilisées.

