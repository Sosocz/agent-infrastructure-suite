# Contre-expertise V2 (R4, R5, revue de lancement) — Claude, 15/12, T29

Script indépendant : `python -m research.validation.v2_counter` → `v2_counter.json` (≈ 2 s). Écrit sans lire ni
importer `research/v2/reference/*.py` ni les moteurs ; seul import : mon oracle R15 (`oracle_r15_engine.py`).
Fractions exactes partout.

| Affirmation | Source | Mon calcul | Verdict |
|---|---|---|---|
| Allocation gloutonne des ratios = pire allocation exacte | R4 §4 | 3 000 cas aléatoires (1–4 groupes, N_i ≤ 8) contre énumération de toutes les allocations : 0 désaccord ; listes de ratios non croissantes pour tout N ≤ 29 | confirmé |
| N=10 000, D=100, α=5 % : 294 suffisent, 293 non | R4 §4 | 294 → 4,9828 % ; 293 → 5,0347 % | confirmé |
| 900/100, 0,10/2 €, D=10 : optimum 236/25, 73,60 €, risque 4,992832 % | R4 §4 | recherche exhaustive sur n2 ∈ [0,100], n1 minimal par dichotomie, pire risque par énumération des 11 allocations : 236/25, 73,60 €, 4,992832 % | confirmé |
| Référence proportionnelle 232/26, 75,20 €, 4,988374 % | R4 §4 | = plus petit total avec n1 = arrondi(0,9 n) ; le 9:1 strict donne 234/26, 75,40 € | confirmé, préciser « arrondi » |
| Tout dans le groupe bon marché : pire risque 100 % | R4 §4 | 1 | confirmé |
| Sous-lot de taille s : au plus min(D, s) défauts | R4 §5 | 284 configurations N ≤ 8 : 0 écart | confirmé (élémentaire) |
| Fencing : publication tardive refusée | R4 §6 | mon propre modèle (2 agents, claim/expire/publish, ≤ 7 pas, 659 180 pas explorés) : 0 violation, 4 500 publications périmées refusées | confirmé sur modèle ; comptes non comparables aux 5 125 transitions de R4 (autre modèle). Ne prouve rien sur PostgreSQL |
| Set packing ; composantes connexes sous-estiment | R5-B | 1 500 cas : branchement récursif = force brute, 0 désaccord ; {A},{A,B},{B} → 2 disjointes, 1 composante ; sous-estimation dans 627/1 500 cas | confirmé |
| Fréchet : 0,99^100 = 36,6032 % si indépendant, [0 ; 0,99] sans hypothèse | R5-C | idem, et les deux bornes sont atteintes sur un espace à 100 atomes (échecs disjoints / emboîtés) | confirmé |
| Risque répété : 12739588907/4327577364110 (0,29438 %) et 5,72585 % sur 20 ; prior (1,9) 2,17796 % et 35,62248 % | revue §B | DP de chemins hypergéométriques avec mon oracle, sans `operating_characteristics` : fractions **identiques** | confirmé (même oracle de décision ; la chaîne de probabilité est indépendante du moteur) |

## Réserves

1. R-MCP-1 n'est pas une innovation : test à zéro défaut, pire cas sur la répartition, connu (audits stratifiés,
   SUITE, Spertus et al.). Gain mesuré 2,13 % sur un seul exemple ; ne pas en tirer un argument commercial.
2. R-MCP-3 et R5-A : les modèles finis vérifient la logique, pas le code. Seuls des tests PostgreSQL concurrents
   (crash, réponse perdue, heartbeat tardif) valident Sync et les reçus d'action.
3. R5-B : « disjoint sur origines enregistrées » ≠ indépendance. Wording corrigé dans README, docs/README,
   docs/concepts.md et l'accueil du portail (« separate observer » au lieu de « independent evidence »).
4. Revue §B : la garantie R15 est par audit. Limites documentées dans `docs/certification.md` (audits répétés,
   sous-lots, artefacts externes non figés, contrôles supposés justes). Le budget par famille (T30, Codex2) reste à
   relire avant toute promesse multi-audits.
5. R5-C : aucun calcul du produit ne multiplie des probabilités de réussite supposées indépendantes (recherche dans
   `backend/`, `docs/`, SDK, portail). `backend/engines/adaptive.py` (R11, expérimental, non exposé) pose
   l'indépendance comme hypothèse explicite : à garder hors API.
