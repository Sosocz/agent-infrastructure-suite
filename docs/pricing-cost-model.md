# Coûts et proposition de tarification — 19 décembre 2026

## Mesures AIS observées

360 appels HTTP locaux, vingt par produit et taille, PostgreSQL réel, Python 3.13.14. Opérations mesurées : Verify/Audit prepare, Transfer validate, Independence analyze, Topology solve, Sync create_workspace. Ces appels ne couvrent pas le coût complet de chaque cycle métier. CPU = application et client ; PostgreSQL tourne séparément.

| Produit | Taille | p50 ms | p95 descriptif ms | CPU app+client moyen ms | SQL moyen |
|---|---:|---:|---:|---:|---:|
| verify | 1 | 10.18 | 18.78 | 10.94 | 19 |
| verify | 100 | 10.29 | 11.38 | 9.38 | 19 |
| audit | 1 | 12.05 | 13.24 | 11.72 | 23 |
| audit | 100 | 13.97 | 14.47 | 10.94 | 23 |
| transfers | 1 | 7.68 | 8.69 | 9.38 | 10 |
| transfers | 100 | 6.67 | 7.87 | 4.69 | 10 |
| independence | 1 | 8.22 | 9.90 | 6.25 | 12 |
| independence | 100 | 8.91 | 9.94 | 7.03 | 12 |
| topology | 1 | 8.76 | 9.68 | 8.59 | 14 |
| topology | 100 | 24.79 | 34.08 | 25.78 | 14 |
| sync | 1 | 8.87 | 10.38 | 8.59 | 14 |
| sync | 100 | 7.94 | 9.03 | 7.03 | 14 |

Sync conserve un seul membre pour les trois étiquettes de taille. Les requêtes Audit utilisent des populations synthétiques distinctes. Les transferts ne copient aucun artefact. Aucun LLM ni fournisseur payant appelé. Aucune facture hôte ou mesure électrique disponible. RAM, stockage longue durée, coût des sauvegardes, temps de support et fréquence des gros cas restent à budgéter. Le solveur peut coûter davantage sur des instances difficiles.

## Proposition à soumettre au propriétaire

Conserver des crédits prépayés par outil, et rendre un engagement mensuel facultatif. Candidat pilote : 1 crédit pour les appels Verify, Audit, Transfer, Independence et Sync ; 4 pour Topology. Il s’agit de poids de départ à valider sur les tailles hautes et sur les routes de lecture ; les plafonds techniques restent indispensables. Une mission complète consomme plusieurs appels. Le code accepte des coûts par module configurés, et conserve les compteurs mensuels. Ces poids ne sont pas activés dans les plans par défaut.

Prix candidat : 2 000 crédits pour 10 EUR hors taxes, soit 5 EUR pour 1 000 crédits. Ne pas publier ni activer sans validation. Ce prix peut couvrir le scénario suivant, dont tous les coûts sont hypothétiques et doivent être remplacés par des devis et factures : 120 EUR de frais complets mensuels alloués au pilote et 100 000 crédits payants réellement consommés dans le mois. Cela donne 500 EUR de chiffre d’affaires brut. Avec cinquante achats de 10 EUR, la composante paiement standard supposée à 1,5 % + 0,25 EUR donne 20 EUR, laissant 360 EUR après ces deux postes, soit 72 % du revenu. Ce taux est une marge de scénario, avant tout poste omis, fiscalité, impayés et remboursements. Pour un pack consommé sur plusieurs mois, allouer aussi les frais mensuels correspondants.

Pour ce même scénario, le seuil de couverture mensuel est ceil(120 / (10 - 0,40)) = 13 packs, soit 26 000 crédits vendus, sous hypothèse de coûts variables additionnels nuls. Une marge cible de 70 % exige un coût complet attribuable au pack au plus égal à 2,60 EUR, frais de paiement déduits séparément. Si support et rétention font dépasser cette borne, augmenter le prix ou limiter le périmètre avant vente.

Les frais publiés Stripe France utilisés dans le scénario concernent certaines cartes EEE ; la page indique aussi des frais Billing distincts pour les abonnements. Les autres cartes, conversions, taxes et services peuvent changer le coût. Référence consultée le 19 décembre 2026. [Tarifs Stripe](https://stripe.com/fr/pricing). Le site Hetzner consulté ne fournissait pas un devis chiffré exploitable dans sa page rendue ; aucun prix hôte inventé. [Cloud Hetzner](https://www.hetzner.com/cloud/).

Reproduction des mesures : TEST_DATABASE_URL dédié en boucle locale, PYTHONPATH sdk/python;., python -m scripts.product_costs. Résultats bruts dans research/commercial/product-costs-20261219.json. Une rentabilité réelle demande les coûts facturés, volumes et temps de maintenance du déploiement cible.

## Surcoût du débit de crédits

Une seconde exécution de 360 appels avec AIS_COST_BENCH_CREDITS=1 conserve les dix-huit groupes de charge. Dans chaque groupe, le débit ajoute exactement deux instructions SQL : UPDATE conditionnel du solde et INSERT dans le journal. Le débit précédent à plusieurs lectures a été remplacé par cette opération atomique, sans modifier les garanties de concurrence, de rejeu ou de rollback. Les quatre tests commerciaux passent après optimisation. Les durées des deux séries ne constituent pas une estimation appariée de régression. Données dans research/commercial/product-costs-credits-20261219.json. Le compte du benchmark reçoit un financement de fixture interne dans sa propre organisation synthétique.
