# SDK Python et TypeScript

Ces clients couvrent les trois modules prioritaires. Voir les [recettes locales](../README.md) et les exemples [Python](python/examples/invoices.py) et [TypeScript](typescript/examples/invoices.mjs). Le regroupement des rôles dans les exemples est réservé aux données synthétiques. En exploitation, l’observateur contrôle les résultats dans un processus indépendant.

Installer le paquet local `sdk/python` ou définir PYTHONPATH sur ce dossier. Compiler TypeScript avec `npm run build -w sdk/typescript`. Les clients prennent l’origine sans /v1 et une clé par instance. Utiliser HTTPS ou HTTP sur la boucle locale. Exécuter le client TypeScript côté serveur. Les exemples attendent AIS_API_URL, AIS_MANAGER_KEY, AIS_AGENT_KEY et AIS_OBSERVER_KEY.

| Opération | Python | TypeScript |
|---|---|---|
| Mission | create_job, list_jobs, close_job, replay | createJob, listJobs, closeJob, replay |
| Observation, dépense ou revue | record | record |
| Coverage | coverage, missing, discrepancies | coverage, missing, discrepancies |
| Contract | create_contract, validate, report, violations | createContract, validate, report, violations |
| Economics | budget, costs, compare, forecast | budget, costs, compare, forecast |

La liste facultative `critical` doit être incluse dans les obligations du manifeste. Une omission critique bloque le contrat à la clôture. Un champ financier absent peut signaler un droit manquant. Les montants sont des micro-euros entiers, sans conversion de devise. La fraction `micros_per_validated_item` est renvoyée avec numérateur et dénominateur en chaînes lisibles par BigInt. Elle est indéfinie si aucun élément n’est validé ou si la facture reste incertaine. Pour le calcul agrégé, seules les missions clôturées et facturées entrent dans la somme. Le client JS rejette les entiers JSON hors de sa plage exacte.

## Sémantique des événements

La clé logique est le quadruplet organisation, source authentifiée, mission, identifiant d’événement. Pour réessayer, envoyer le même contenu sous la même clé. Une répétition identique reste idempotente après clôture, une modification sous la même identité renvoie 409. Un nouvel événement tardif est refusé avec 409. Le client ne réessaie aucune écriture automatiquement.

Le serveur sérialise l’écriture et la clôture par verrou sur la ligne de mission. La migration 0002 fixe un ordinal aux nouvelles observations. Les lignes plus anciennes restent ordonnées par réception, source et identifiant. La migration 0003 étend la clé au périmètre de la mission. Le contrôle `GET /v1/jobs/{id}/replay` exige un gestionnaire avec les modules de la mission. Il recalcule la projection et compare la décision et l’empreinte à celles de la clôture. Une version indisponible renvoie 409. La lecture historique conserve la décision enregistrée.

La politique 2 invalide la revue humaine si un nouveau triplet élément, format et empreinte est attesté. Une facture seule, un échec ou une preuve déjà vue ne la révoque pas. Les anciennes missions conservent leur politique initiale. Un délai dépassé ou un dépassement de plafond déjà facturé provoque un refus anticipé. Sinon la décision reste indéterminée avant clôture. La durée court à partir de la création de la mission.
