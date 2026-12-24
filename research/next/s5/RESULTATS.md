# S5 : quels souvenirs montrer ? Bilan

24 décembre 2026. Critères écrits avant mesure dans [PROTOCOLE.md](PROTOCOLE.md). Tout est gardé, y compris ce qui échoue.

**En une phrase.** Quand les règles changent sans prévenir, faire vieillir les souvenirs rend 5 à 6 points de réussite à un petit modèle. C'est une méthode connue. Notre ajout n'apporte presque rien, et dire au modèle « le plus récent fait foi » le fait échouer davantage.

| Hypothèse | Annoncé | Mesuré | Verdict |
|---|---|---|---|
| V1. Comparer le sens plutôt que les mots | +5 points de vues justes | +0,4 (−0,04 à 0,84) | Réfutée |
| V2. Notre choix contre le sens seul | +10 après le changement, 1 perdu avant au plus | +17,9 après, 1,08 perdu avant | Manquée de peu |
| V3. Notre règle des deux erreurs, en plus de l'âge | +2 points | +1,6 (1,25 à 1,93) | Manquée |
| V4. Notre choix contre les mots, réussite du modèle | +10 points sur les deux modèles | +5,8 Granite, +4,9 Gemma | Manquée |
| V5. Notre choix contre une simple consigne | +3 points sur les deux modèles | +9,8 et +9,8 | Confirmée, avec réserve |

**La réserve de V5.** La consigne, avec les souvenirs rangés du plus ancien au plus récent, coûte 4,2 points sur chaque modèle. L'avantage réel contre les mêmes souvenirs sans consigne est de 5,6 et 5,7 points. On ne sait pas ce qui nuit, la phrase ou l'ordre : les deux changent ensemble.

**Ce que la vue juste ne dit pas.** Notre choix met le bon code en avant dans 84 % des cas après le changement ; les modèles réussissent 57 et 58 %. Le reste n'est plus un problème de souvenirs choisis mais de lecture.

## Décision

- Le vieillissement des souvenirs est à **réutiliser** (catégorie 1), avec un réglage propre à chaque usage. Pas de moteur AIS à créer.
- La règle des deux erreurs reste dans le dossier de recherche. Elle n'est pas intégrée.
- La consigne « le plus récent fait foi » est déconseillée sur ces deux modèles. Rien ne permet de l'étendre aux grands modèles.
- La mémoire n'est plus la direction principale. On y revient seulement avec une question neuve. Voir [la carte](../s6/CARTE.md).

## Limites

Changement provoqué par nous, d'un coup, à mi-parcours. Un seul métier (contrats) pour la confirmation, douze sens dans la partie avec modèle, deux petits modèles, quatre séries. L'âge de demi-vie (300 tâches) vient d'autres données et n'a pas été réglé ici.

Sources et licences : [../s6/SOURCES.md](../s6/SOURCES.md). Refaire : `s5/fetch.py`, `bench_views.py`, `s5/collect.py show` par `s4/run.sh`, `bench_show.py`.
