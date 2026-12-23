# Limites connues V1 — ce que le service ne prouve pas

Auteur : `claude` · 2026-12-14 · v0.1. Ce document est destiné aux clients et aux équipes : chaque limite doit être
visible dans la documentation publique avant tout pilote.

## Transverses

1. **Une empreinte prouve l'intégrité, pas la qualité.** Un SHA-256 valide atteste que l'observateur a vu des octets,
   pas que le résultat est juste (`PROJET.md` : « lire un fichier ne prouve pas sa compréhension »).
2. **L'observateur est de confiance.** Si l'agent et l'observateur sont la même entité, ou s'ils sont de connivence, la
   couverture « attestée » n'a pas plus de valeur qu'une déclaration. La séparation des rôles est technique (clés
   distinctes), pas organisationnelle. Le service ne peut pas la vérifier. Atténuation : clés observateur exploitées
   par une autre équipe, et une contre-vérification par échantillonnage (piste de recherche 1).
3. **Les horloges sont celles du serveur.** Les délais et TTL reposent sur l'horloge PostgreSQL (`clock_timestamp()`),
   non monotone en cas de correction NTP. Un saut d'horloge peut décaler une décision `deadline` ou `expired` de la taille du saut.
4. **Isolation multi-tenant.** Elle repose sur la RLS PostgreSQL et sur un rôle applicatif sans `BYPASSRLS`. Une erreur
   de configuration de la base (rôle superuser, RLS désactivée) annulerait l'isolation. Il faut un test croisé à chaque
   déploiement, pas seulement en CI.
5. **Données de démonstration.** Les chiffres du brief (100 factures, 34,20 €, 9 480/10 000) sont des **jeux de test** et
   ne constituent pas des mesures client.

## Par moteur

- **Coverage.** Le manifeste est fourni par le client : une obligation absente du manifeste n'est jamais signalée.
  La complétude du manifeste lui-même est hors périmètre.
- **Contract.** Il n'y a que 6 clauses fermées. Aucune règle composée (OU, conditions) en V1. Une mission ouverte
  reste `unknown`, sauf violation définitive (D7, rejet anticipé irréversible, implémenté le 14/12 à 23:39).
- **Economics.** Euro uniquement (D9). Les montants sont déclarés par l'observateur : le service ne les rapproche pas
  d'une facture fournisseur. `billed` signifie « déclaré facturé », pas « vérifié contre la facture ».
- **FailureBank.** Il n'y a pas de risque sans dénominateur (P20). Les réussites doivent venir du même cadre
  d'échantillonnage que les échecs, sinon le risque est biaisé dans un sens inconnu. Recherche lexicale seulement :
  pas de similarité sémantique en V1.
- **Dataset Passport.** La licence et la présence de données personnelles sont **déclarées**, jamais vérifiées. Sans
  signature (V2), l'identité de l'émetteur n'est pas prouvée. En V1, le contenu est haché en mémoire, ce qui impose
  une limite de taille tant que la variante par flux n'existe pas.
- **Agent Transfer.** Seule la structure (DAG, frontière, empreintes) est vérifiée. La sémantique des tâches est opaque :
  le service ne garantit pas qu'un autre framework interprétera une tâche de la même façon.
- **Experiment Vault.** La comparaison porte sur des métriques déclarées. Le service n'exécute pas le code. Le
  non-déterminisme matériel (GPU, ordre des réductions flottantes) peut rendre une égalité exacte impossible : il faut
  alors une politique de tolérance déclarée **avant**. Pas de verdict statistique en V1 pour le stochastique (D22).
- **Knowledge Expiration.** `valid` signifie « dans son TTL et sans changement de version connu », pas « vrai ».
  Une source modifiée sans changement d'identifiant de version (ETag) n'est pas détectée.
- **Trust.** La décision ne vaut que ce que valent les contrôles fournis : un contrôle manquant n'est pas un contrôle
  réussi. Il doit être déclaré `inconnu` par le moteur concerné, pas omis.
