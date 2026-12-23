# Independence et quorum T91 · Cohorte arithmétique locale documentée

131 paires d'entiers sont générées avec une vérité mathématique indépendante.
Pour 128 paires, les deux entiers absolus sont g·r et g·(r+1), donc leur PGCD est
g. Les signes varient. Trois cas à zéro complètent la cohorte. Les données sont
synthétiques et tous les résultats attendus sont construits avant les calculs.

Quatre implémentations effectuent le calcul sur trois runtimes locaux :

- CPython `math.gcd`, implémentation native de la bibliothèque standard.
- Algorithme binaire de Stein écrit en Python, sur le même runtime CPython.
- Algorithme euclidien écrit en JavaScript sur Node.js BigInt.
- `System.Numerics.BigInteger.GreatestCommonDivisor` sur .NET via PowerShell.

Les quatre témoins rendent 131/131 résultats exacts. Le banc enregistre versions,
entrées, résultats et temps avec `research/program/independence_local_t91.py`.
Les bibliothèques natives sont identifiées, sans audit complet de leurs algorithmes
internes. Tous les calculs partagent ici le même ordinateur et jeu d'entrée.

Une seconde expérience modifie volontairement le **jeu d'entrée synthétique**
en multipliant chaque entier par deux. Les mêmes quatre programmes sont exécutés,
sans modification de leur code ou runtime. Ils s'accordent tous sur un nouveau
PGCD ; 130 résultats sur 131 sont désormais faux par rapport à la proposition
originale. Le cas (0,0) reste correct. L'accord entre plusieurs implémentations
ne détecte donc pas une corruption commune de la donnée sur ce banc.

Le graphe de provenance complet déclaré contient les domaines de runtime,
les codes d'implémentation, la spécification PGCD, la plateforme locale et la
fixture d'entrée. Independence trouve un ensemble disjoint de cardinalité 1,
exact. Un modèle conditionnel prend explicitement la spécification, la plateforme
et la fixture comme préconditions fiables. Dans ce périmètre restreint, les deux
témoins Python gardent un domaine commun et l'ensemble disjoint maximal contient
3 représentants. Ce résultat porte uniquement sur les domaines déclarés ; il ne
prouve pas l'exhaustivité des causes possibles ni une indépendance statistique.

Avec quatre témoins et une tolérance à une défaillance de domaine, le quorum 3
ne peut être garanti disponible. Dans le modèle conditionnel, le pire domaine
affecte les deux témoins Python. Après sélection d'un représentant par runtime,
trois témoins et un quorum 2 garantissent à la fois anti-capture et disponibilité,
sous les hypothèses que les autres témoins demeurent corrects et disponibles.
Dans le modèle complet, une unique cause commune peut affecter les quatre.

Les résultats de l'analyse et du quorum correspondent exactement aux reçus
obtenus par REST, SDK Python et MCP sur PostgreSQL. La preuve brute est dans
`research/program/results/independence-local-t91.json`. Le banc établit le
comportement des moteurs sur une cohorte locale documentée et illustre la
sensibilité à la délimitation de provenance. Il ne valide pas l'indépendance
réelle de fournisseurs IA, ni la complétude d'une ontologie de leurs dépendances.
