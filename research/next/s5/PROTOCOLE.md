# Cycle S5 : quels souvenirs montrer ?

Ouvert le 24 décembre 2026, 02 h 39. Écrit avant toute mesure. Les ajouts sont datés, rien n'est réécrit.

## Pourquoi

S4 (`../s4/RESULTATS.md`) : une seule pièce faisait le travail, montrer les souvenirs proches. La moitié des échecs restants : bon code en mémoire mais pas montré (18 %), ou souvenirs périmés montrés (32 %). Relire ne répare ni l'un ni l'autre.

**Question.** À nombre égal de souvenirs montrés, quel choix met le bon code sous les yeux du modèle, sans les codes périmés ?

## Déjà connu, à ne pas revendiquer

- Un fait périmé montré nuit plus qu'un fait sans rapport ([2610.36308](https://arxiv.org/abs/2610.36308)). Plus de souvenirs peut donc nuire.
- La ressemblance ne sépare pas un fait contredit d'un fait répété ; avec une clé (sujet, relation), un remplacement exact suffit ([MemStrata, 2606.26511](https://arxiv.org/abs/2606.26511)).
- Couvrir les étiquettes aide quand il y en a beaucoup ([2510.17940](https://arxiv.org/abs/2510.17940)).
- Retirer d'une mémoire les exemples que leurs voisins contredisent : Wilson 1972. Voisins pondérés par l'âge : littérature sur la dérive.

**Reste ouvert ici** : nos souvenirs n'ont **pas de clé**. Rien ne dit que deux messages parlent de la même chose. Il faut deviner la péremption à partir de souvenirs plus récents et ressemblants.

## Données

- **Mise au point** : Banking77, CLINC150. Déjà lues en S3 et S4. Tout résultat y est exploratoire.
- **Confirmation** : LEDGAR, clauses de contrats (LexGLUE, CC-BY-4.0). Autre métier, jamais ouvert dans ce projet. Il ne sera lu qu'après le gel de la méthode.
- Codes tirés au hasard et échangés à mi-parcours : le changement est **provoqué**, comme en S4. Limite connue.

## Mesure sans modèle de langage

8 souvenirs montrés, comme en S4. **Vue juste** : le bon code actuel est montré, et plus souvent que l'ancien code du même sens. En S4, le modèle réussissait 87 % des vues justes et 13 % ou moins des autres. Intervalles : tirages de séries entières.

## 24 décembre, 02 h 41 : exploration, puis gel

Exploration sur Banking77 et CLINC150, 12 séries de 600 tâches par case, environ vingt-cinq variantes, deux passages. Second passage dans `notes/exploration.txt`, code dans `explore.py`. Appris : le sens bat les mots ; limiter le nombre de souvenirs par code n'aide pas la vue juste ; contredire un souvenir par ses voisins plus récents jette trop de bons souvenirs ; vieillir les souvenirs aide beaucoup après un changement.

**Méthode gelée, « chosen »** : ressemblance de sens (all-MiniLM-L6-v2), divisée par deux toutes les 300 tâches, et retrait d'un code qui trompe deux fois de suite alors que les trois plus proches souvenirs étaient unanimes ; seuls ses souvenirs plus vieux que la première erreur sont écartés. Bras `2 strikes of 3, age 300` de `explore.py`.

**Sans modèle de langage**, sur LEDGAR, 40 séries de 600 tâches, 12 et 40 sens, moyenne des deux. Clauses de 400 caractères au plus.

- **V1.** Le sens bat les mots : 5 points de vues justes en plus, toutes tâches.
- **V2.** « chosen » bat le sens seul : 10 points de plus après le changement, et 1 point perdu au plus avant.
- **V3.** Nos deux strikes ajoutent à l'âge seul : 2 points de plus après le changement. *C'est la seule pièce qui ne soit pas une méthode connue telle quelle.*

**Avec un modèle**, LEDGAR, 12 sens, 4 séries de 300 tâches, changement à 150, mêmes souvenirs vérifiés pour tous les bras, Granite et Gemma. Cinq bras : mots (S4), sens, sens avec consigne (« du plus ancien au plus récent, les codes peuvent changer, le plus récent fait foi », ordre des dates), « chosen », « chosen » avec consigne.

- **V4.** « chosen » bat les mots de 10 points de réussite, sur les deux modèles.
- **V5.** « chosen » bat le sens avec consigne de 3 points, sur les deux modèles. Sinon, une phrase dans la consigne suffit et le moteur est inutile.

Critère atteint : seuil sur l'estimation **et** borne basse à 95 % au-dessus de zéro. Holm sur les cinq. Un bras à plus de 2 % de réponses inutilisables annule la série. Ce qui serait exploratoire : « chosen » avec consigne, tâches avant et après séparées, coût en jetons.

**24 décembre, 02 h 43. V1, V2, V3 manquées** (`../results/s5_views.json`). V1 : +0,4 point. V2 : +17,9 points après, mais 1,08 perdu avant pour 1 permis. V3 : +1,6 point pour 2 demandés. Le gain vient presque tout de l'âge, méthode connue. Méthode inchangée pour la suite.

**24 décembre, 03 h 29. V4 manquée, V5 confirmée** (`../results/s5_show.json`, 1 200 clauses par modèle et par bras, aucun bras annulé). V4 : +5,8 points sur Granite (3,0 à 8,7), +4,9 sur Gemma (2,2 à 7,8), pour 10 exigés. V5 : +9,8 (6,9 à 12,8) et +9,8 (7,2 à 12,8), pour 3 exigés ; tient après Holm sur les cinq. **Réserve ajoutée après lecture** : la consigne datée fait *perdre* 4,2 points sur chaque modèle, donc V5 bat un adversaire affaibli. Contre le sens seul, sans consigne, le gain est de 5,6 et 5,7 points (exploratoire).
