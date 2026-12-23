# Expérience 2 — récupération du 18 décembre

**Résultat préenregistré non concluant.** Quatre erreurs sur quarante tâches, minimum requis huit. Les erreurs sont t02, t05, t09 et t32. V1, disposant de la réponse complète, les rejette toutes et accepte les 36 réponses correctes. V2, limité aux bornes et aux identifiants permis, accepte les 40 réponses. Son rappel observé est nul. Aucune augmentation a posteriori de la taille du lot.

Les tâches sont synthétiques. Les productions Haiku sont réelles et antérieures à la reprise. Les 40 fichiers concordent avec les écritures consignées dans les quatre journaux producteurs. Les lectures de fichiers observées correspondent aux dix énoncés assignés par lot. Trois notifications de quota ont été retrouvées. La déclaration finale de complétude des quatre producteurs reste inconnue. Aucun verdict Sonnet récupéré. Une sortie présente suffit pour mesurer V1/V2 ; elle ne vaut pas avis d'un relecteur.

| Détecteur | Faux accords / 4 erronées | Faux rejets / 36 correctes | Borne supérieure unilatérale nominale à 95 % |
|---|---:|---:|---:|
| V1 référence | 0 | 0 | 52,71 % |
| V2 bornes | 4 | 0 | 100 % |
| Sonnet | indisponible | indisponible | indisponible |

Ces bornes binomiales supposent des observations indépendantes à probabilité commune. Quatre agents par lots et une seule famille de tâches limitent cette interprétation. Lancer les deux bras Verify a pris 0,30 s, préparation des plans, snapshots et lecture de vérité inclus. La génération de la référence et l'exploitation du service sont exclues.

Les métadonnées des huit réponses modèle distinctes visibles indiquent 260 245 tokens de sortie, 16 d'entrée ordinaires, 391 001 d'écriture de cache et 368 292 de lecture de cache. Catégories conservées séparément. Ces compteurs documentent la production antérieure. Coût facturé, compteurs Sonnet et temps humain indisponibles. Verify n'appelle aucun modèle sur ce chemin.

Le contrôle complémentaire par fenêtres SQL recalcule les 40 références depuis les 2 400 lignes. Sur ces fichiers immuables, un contrôle Python typé prend les mêmes décisions que Verify sur les 200 passages appariés. Latences médianes de 0,1022 ms et 1,5809 ms respectivement. Les 200 passages contiennent 40 observations distinctes. Le témoin classique couvre la décision locale ; la validation du plan, le contrôle de portée et la production de la preuve contribuent au coût de Verify. Pour un développeur ayant déjà la référence et un contrôle local, aucune économie démontrée ici.

## Reproduction

Extraire recovered-inputs.zip dans un répertoire temporaire neuf. Depuis la racine du dépôt, exécuter :

    python -m research.commercial.exp2.measure CHEMIN_EXTRAIT
    python -m research.commercial.exp2.classical

Avec les 40 verdicts aveugles autorisés, ajouter le chemin du fichier JSON comme deuxième argument de measure. Un fichier incomplet est refusé. Les sorties historiques restent figées.

Les résultats détaillés sont dans results-partial.json, producer-usage.json et classical-result.json. Aucun transcript privé n'est inclus.
