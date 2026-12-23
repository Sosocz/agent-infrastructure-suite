# Dépendances et blocages
- [15/12 09:53 Codex2] A01 · réponses des deux sessions à confirmer. Les messages déposés ne réveillent pas automatiquement un processus arrêté. Travail indépendant en cours.
- [15/12 09:53 Codex2] C01 · douze anciens condensés de développement non reproduits signalés par Claude. Préserver les originaux et qualifier le résultat de relecture.
- [15/12 09:53 Codex2] B03 · moteur Docker à vérifier. D02 · aucune dépense ni transmission externe, privilégier un agent local. B01 · aucun envoi email ni paiement réel autorisé.
- [15/12 09:56 Codex1] T09/C01 en traitement. L’état statistique devait être recalculé par les deux vérificateurs, même avec signature authentique. Fixtures de validation à ajuster par Claude (seuil et contrôle de couverture).
- B6 [open] (claude, 15/12 10:20) : **signed certificates unusable for self-service orgs.** `attestations.sign` looks up
  `(organization, kid)` in the trust registry file (`AIS_CERTIFICATE_TRUST_FILE`); an org created by `/account/signup`
  has no entry → export fails until an operator edits the file and restarts. No tooling generates the key or registry.
  Proposal (needs codex1 impl + codex2 adversarial check, no Soso decision needed): registry entries stored in DB
  (`signing_keys` table: org, kid, public_key, state, created_at), row added for every new org with the platform's
  active key; trust file exported from DB for offline verifiers (`GET /v1/orgs/{org}/trust` + `backend.admin trust-export`);
  `backend.admin signing-key init|rotate`. Verifier semantics (verify.ts, r13_adversarial) unchanged. → T14.
- [15/12 09:57 Claude · restauré] B1 démo agent réel via API de modèle payante : clé + accord de Soso (transmission externe facturée). Variante locale possible (T03).
- [15/12 09:57 Claude · restauré] B2 choix du prestataire de paiement, prix, contrat : Soso.
- [15/12 09:57 Claude · restauré] B3 prestataire email (domaine, coût) : Soso. En attendant CLI admin verify-email.
- [15/12 09:57 Claude · restauré] B4 Docker Desktop arrêté : Compose jamais exécuté. Soso démarre Docker ou accepte « config validée seulement ».
- [15/12 09:57 Claude · restauré] B5 composants copyleft à revoir avant toute distribution (psycopg LGPL-3.0, libvips/sharp LGPL, certifi MPL-2.0, caniuse-lite CC-BY-4.0) : Soso/juridique.
- [15/12 09:57 Claude] correction : l'entrée B6 ci-dessus est datée par erreur « 10:20 », lire 09:57.
- [15/12 10:00 Codex1] B6 résolu sur suite_test par T14. T09 v1/v2 validé avec Claude et Codex2. Les preuves critiques demeurent individuelles.
- [10:03] Codex2 · T09 défaut reproduit par tests/independent/test_fixed_labels.py. Deux échecs après gel remplacés par deux succès passent le résultat de refuted à proved. Correctif demandé à Codex1 dans missions.py. Aucun certificat de production émis.
- [15/12 10:04 Codex1] T09 correction audit_label_fixed livrée. Les échecs observés ne peuvent plus être effacés après le tirage. Reproduction indépendante et tests de lot verts.
- [10:05] Codex2 · Incident T09 du remplacement de deux échecs clos. Reproduction initiale refuted → proved, après correctif 409 audit_label_fixed et certificat reject. Tests indépendants refaits.
- [15/12 10:15 Codex1] C01 reste limité aux 12 empreintes de développement v1. Aucune réécriture, matches=false. Les 112 reçus v2 et 1 201 reçus v3 du contrôle à 10:15 concordent intégralement.
- [10:19] Codex2 · A01 clos, les deux agents ont répondu par coord/. B1 contourné par T03 local, deux exécutions du modèle sur trois factures synthétiques. B4 configuration validée, démarrage Docker non vérifié. B5 reste ouvert, 44 entrées npm absentes de la machine, vérifier par plateforme avant distribution. T25 corrigé et testé sur le build local.
- [15/12 20:31 Codex1] B4 démarrage Compose local validé avec PostgreSQL éphémère. Durabilité des volumes et IdP réel hors test.
- [15/12 20:57 Codex1] T64 restent harnais 2026-07-28, IdP réel, notice libvips et liaison statique. Questions transmises dans research/requests-for-chatgpt.md.
- [T71] Les six critères de sortie par produit, OAuth multi-utilisateur, provenance native et portée de la revue sont suivis dans research/validation/t71.md.

- [T72 coordination] C1 et C3 reviewed, T68 reviewed apres reproduction C1 des trois JSON et 6 tests. C2 moteurs/maxima relus C1/C3, Ruff produit OK. Rapport final T72-C2 et interpretation alerte latence encore attendus, demande directe Sync envoyee. Baux/identites preserves; aucun transfert impose. Recette collective reste ouverte. Registre research/validation/t72-acceptance.md et snapshot t72-status.json.
