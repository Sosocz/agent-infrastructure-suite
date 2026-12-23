# Interopérabilité latente hétérogène, T78 (Claude)

Protocole figé avant la mesure : `latent-hetero-protocol.json`
(sha256 `1f0f0447…5588`). Script : `latent_hetero.py`. Résultats bruts :
`results/latent-hetero-t78.json`. Exécution locale uniquement (RTX 3060), sans téléchargement ni
dépense.

## Question

Deux modèles d'architectures différentes :

- all-MiniLM-L6-v2 : encodeur BERT, 384 dimensions, WordPiece ;
- Qwen3-0.6B-Base : décodeur, 1024 dimensions, BPE.

Peuvent-ils échanger des représentations latentes au moyen d'une traduction apprise sur des phrases
d'ancrage communes ? Concrètement : une capacité apprise uniquement dans l'espace latent du
récepteur fonctionne-t-elle sur des latents envoyés par l'autre modèle ?

Corpus : 7 500 phrases issues des Markdown du dépôt. Le découpage se fait par fichier :
3 603 phrases d'entraînement et 2 104 de test, sans aucune phrase de test vue pendant
l'apprentissage. Tâche : prédire le dossier d'origine. Hasard en recherche : 1/2000. Classe
majoritaire du test : 0,508.

## Résultats (IC 95 % exact de Clopper-Pearson)

Sens principal : MiniLM → Qwen (couche 14). Sonde native Qwen : **0,779** [0,761 ; 0,797].

| Ancres | Méthode | Recherche top-1 | Transfert de la sonde |
|---|---|---|---|
| 3 603 | ridge | 0,317 [0,296 ; 0,337] | **0,695** [0,675 ; 0,715] |
| 3 603 | Procrustes orthogonal | 0,001 | 0,182 |
| 3 603 | représentations relatives | 0,004 | 0,670 [0,649 ; 0,690] |
| 1 024 | ridge | 0,209 | 0,606 |
| 256 | ridge | 0,046 | 0,577 |
| 64 | ridge | 0,015 | 0,425 |
| 64 | représentations relatives | 0,003 | **0,660** [0,639 ; 0,680] |

Sens inverse : Qwen (couche 14) → MiniLM. Sonde native MiniLM : 0,696.

| Ancres | Méthode | Recherche top-1 | Transfert de la sonde |
|---|---|---|---|
| 3 603 | ridge | **0,584** [0,562 ; 0,606] | **0,754** [0,735 ; 0,773] |
| 256 | ridge | 0,154 | 0,716 |
| 64 | ridge | 0,021 | 0,660 |

## Verdicts du protocole

- **H1 (recherche ≥ 0,5) : ÉCHEC** dans le sens principal (0,317). Le résultat reste environ
  600 fois supérieur au hasard, mais la traduction ne transmet pas l'identité de chaque phrase
  assez fidèlement.
- **H2 (transfert ≥ 0,8 × natif et borne basse > majorité) : RÉUSSITE** avec toutes les ancres :
  0,695 ≥ 0,623, et 0,675 > 0,508. Une capacité apprise seulement dans Qwen fonctionne sur des
  latents produits par MiniLM.
- **H3 (nombre minimal d'ancres pour H2, ridge) : 3 603.** Avec 1 024 ancres, on obtient 0,606,
  sous le seuil de 0,623.

## Observations (hors critères figés, à confirmer)

1. **L'asymétrie de capacité.** Traduire du grand modèle vers le petit fonctionne nettement mieux :
   recherche 0,584 au lieu de 0,317, et une sonde transférée (0,754) qui dépasse la sonde native de
   MiniLM. Une traduction linéaire ne peut pas créer l'information absente des 384 dimensions de
   l'émetteur. Pour l'interopérabilité entre IA, le sens « riche → pauvre » est donc le plus sûr.
2. **La granularité dépend de la méthode.** Les représentations relatives (sans apprentissage, 64
   ancres) transmettent le *thème* (0,660, soit 85 % du natif) mais pas l'*identité* (recherche au
   niveau du hasard). Le ridge transmet mieux l'identité mais demande environ 50 fois plus d'ancres
   pour le même transfert de thème. Le choix de méthode dépend donc de ce qu'on veut transmettre.
3. **Procrustes orthogonal échoue** (0,182, sous la majorité). Les deux géométries ne sont pas
   isométriques, ce qui invalide l'hypothèse de rotation, souvent faite implicitement.
4. Le centrage avant le cosinus a été ajouté *a posteriori*, à titre exploratoire, et ses effets
   sont mitigés : +0,107 dans le sens inverse, −0,074 dans le sens principal.

## Écarts au protocole

- Le protocole annonçait 4 classes. Le découpage par fichier n'a laissé **aucune** phrase
  `integrations/` dans le test : l'évaluation porte donc sur 3 classes (les sondes en voient 4).
  Ce n'est pas corrigé, pour ne pas toucher au protocole après coup.
- Procrustes a été généralisé (sous-espaces principaux de dimension min(dx, dy)) après un plantage
  dans le sens inverse. Cela ne change rien dans le sens principal.

## Ce que cela ne démontre pas

Ni un raisonnement ni un cache KV partagés entre architectures. Une seule paire de petits modèles,
un seul corpus et une tâche de thème en partie lexicale. Aucune généralisation n'est revendiquée.

## Conséquence pour AIS

On peut proposer un **certificat d'interopérabilité mesurée**. Avant que deux agents échangent des
latents, AIS Pulse mesure sur des ancres réservées la fidélité de la traduction (recherche et
rétention de sonde, avec IC exacts) dans chaque sens. Il refuse le canal si la borne basse est sous
le seuil de la tâche. Les mesures ci-dessus montrent que ce contrôle est nécessaire : la qualité
varie d'un facteur 2 selon le sens et la méthode.
