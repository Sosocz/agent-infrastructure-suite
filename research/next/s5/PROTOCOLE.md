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
