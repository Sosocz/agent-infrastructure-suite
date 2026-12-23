# Programme S2 : résultats

23 décembre 2026. Critères fixés avant mesure dans [PROTOCOLE.md](PROTOCOLE.md). Graine de validation 910023. Chaque chiffre vient de `../results`. Aucune nouveauté scientifique revendiquée : les méthodes de base sont publiées, l'apport possible est leur assemblage vérifiable.

## Vue d'ensemble

| Moteur | Ce qui tient | Ce qui ne tient pas | Avis |
|---|---|---|---|
| `settle` | Données réelles : 28,9 % d'essais inutiles face à une barre, 20,1 % face à l'ancienne version, même verdict dans tous les cas | Avec un quart des essais, seules 4,4 % des comparaisons sont tranchées | **À poursuivre**, utile et sans hypothèse |
| `intent_integrity` | Registre réel tau2 : tous les changements de définition vus, aucune fausse alerte | Un simple recomptage versionné voit la même chose. Changement de domaine jamais expliqué (0 sur 11) | Garder comme fonction, pas comme produit |
| `semantic_contract` | Dossiers médicaux : 11,5 champs envoyés au lieu de 30. Optimum exact sur les cas finis de Dot | **Ne bat pas un arbre de décision** (91,7 % contre 91,9 %, même nombre de champs). Sur les chiffres manuscrits, source rouverte 71,6 % du temps | Réserver aux décisions déclarées et finies |
| `skill_lifecycle` | Leçons inutiles promues 1,5 %, contre 42 % pour « mieux après 20 essais ». Retrait en 96 tâches (médiane) après inversion | Une simple expiration à 200 tâches fait aussi bien. Coût : 1,5 exécution par tâche | À poursuivre si l'expiration ne peut pas être choisie d'avance |
| `epistemic_boundary` | Couverture 100 % quel que soit le masquage simulé, contre 64 % en ignorant l'absence | Très prudent : intervalles larges de 39 à 70 points | Utile pour dire « on ne sait pas » |
| `cascade` | Borne égale à l'énumération, 400 cas sur 400 | L'effet de surprise est rare : 3 flottes sur 48. Aucune flotte réelle mesurée | Attendre de vraies données |
| Cache KV certifié (`frontier`) | Qwen3-0.6B réel : promesse de 10 % rompue 0 fois, contre 49,8 % en choisissant au taux observé | Un petit modèle, un seul jeton d'avance. **Pas nouveau** : la même certification est publiée pour l'éviction ([2609.27981](https://arxiv.org/abs/2609.27981), septembre 2026), trouvée après coup | Voir S3 : choix entre familles |

## Cas finis du protocole de Dot

Écrits par Codex 3 dans `ais-rd`, jamais lancés, exécutés ici (`bench_dot.py`, `s2_dot_cases.json`).

- Contrat au coût minimal, égal à l'énumération, sur température et facture, avant et après changement de tâche. Univers de 32 champs : les 5 champs de la règle retrouvés, optimalité prouvée.
- Sur la facture, la projection métier écrite à la main fait aussi bien. Après changement de tâche, un contrat trop étroit oblige à rouvrir 25 à 37,5 % des dossiers.
- Intention : cinq verdicts justes sur cinq, dont « indéterminé » quand le registre manque.

## Mémoire sur modèle local (section 8)

Qwen4-35B-A3B, 4 flux de 100 tâches, règle inversée après 50 (`s2_memory.json`, réponses brutes dans `data/memory-local.json`).

| Mémoire | Avant | Après | Jetons par tâche |
|---|---|---|---|
| Aucune | 44 % | 38 % | 63 |
| Dix derniers épisodes bruts | **72 %** | **63,5 %** | 319 |
| Leçons ReasoningBank | 53 % | 43,5 % | 556 |
| Leçons sous `skill_lifecycle` | 44,5 % | 41,5 % | 612 |

**Les deux critères fixés d'avance sont manqués.** Le contrôle refuse presque toutes les leçons (une promotion en 400 tâches) et ne fait pas mieux après l'inversion. Les épisodes bruts gagnent, comme dans [2605.12978](https://arxiv.org/abs/2605.12978). Limite : les leçons étaient coupées à 260 jetons, certaines sont tronquées, ce qui défavorise les deux bras à leçons. Suite en S3 : savoir quand un épisode est périmé, plutôt que rédiger des leçons.

## Arrêt d'un vote sur modèle local (section 4)

300 questions, 9 réponses chacune (`s2_votes.json`, `data/votes-local.jsonl`).

- Arrêt certain : même décision que le vote complet, 7,25 réponses au lieu de 9. Adaptive-consistency fait aussi bien (7,21), sans changement de décision observé.
- Promesse de 5 % : 5,94 réponses sur familles connues, soit 34 % d'économie, promesse rompue dans 0,7 % des tirages. **Famille réservée : 8,19 réponses, soit 9 %. Critère de 15 % manqué.**
- Défaut de collecte : réponses coupées à 12 jetons, dernier nombre lu. Quand le modèle développait son calcul, un nombre intermédiaire a été retenu. Les taux de réussite ne mesurent donc pas le modèle. Les comparaisons entre règles d'arrêt restent valables.

## Lectures

| Travail | Ce qu'il apporte | Conséquence pour AIS |
|---|---|---|
| DynaCAST | Abstraction d'état validée par interventions dans un simulateur réinitialisable | Dépôt sans licence : rien copié. Hors de portée sans simulateur |
| [ReasoningBank](https://arxiv.org/abs/2509.25140) | Leçons tirées des succès et des échecs | N'en mesure pas l'effet et n'en retire aucune : c'est la place de `skill_lifecycle` |
| Janus, EMNLP 2026, pages 15604 à 15620 | Compare ancienne et nouvelle mémoire sur 25 tâches environ, garde la meilleure, +2,7 à +4,6 points | **Antériorité la plus proche** de `skill_lifecycle` et d'Adaptive Gate. Pas de contrôle d'erreur, pas de retrait après acceptation. Avec 25 tâches, notre règle refuserait la plupart des petits gains. Dépôt sans licence |
| [PACE](https://arxiv.org/abs/2606.08106), [REUSE](https://arxiv.org/abs/2609.33180), 2026 | Contrôle d'erreur pour un agent qui réutilise son banc | Lues en S3, plus proches d'Adaptive Gate que Janus. Comparaison mesurée dans `s3_gate.json` |
| [Decision certificates](https://arxiv.org/abs/2612.31172), 18 décembre 2026 | Arrêt quand aucune réponse abordable ne peut trancher, 26,8 et 37,9 % de requêtes en moins | Idée directe de `settle`, citée dans le moteur |

## Reproduire

```powershell
cd research/next; foreach ($b in "bench_settle.py","bench_dot.py","bench_s2.py lifecycle","bench_s2.py intent","bench_s2.py epistemic","bench_s2.py cascade") { ../../.venv/Scripts/python.exe $b.Split(" ") }
```
```powershell
cd research/next; ../../.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider test_next.py test_s2.py test_lab.py test_settle.py
```

`bench_s2.py semantic wine|cancer|digits` demande scikit-learn (`ais-rd/.venv-rd2`), `bench_kv.py` demande PyTorch et Qwen3-0.6B.
