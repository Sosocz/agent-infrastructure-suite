# AIS · guide de la version locale

Python 3.13, PostgreSQL 17 et Node 24 pour le SDK TypeScript. Le client et le serveur se distribuent séparément. La configuration des outils utilise une URL de base et une clé par rôle et par produit. Le portail est facultatif.

## Démarrer

Dans les sources serveur, fournir deux secrets locaux distincts via AIS_POSTGRES_PASSWORD et AIS_DB_PASSWORD. Démarrer avec `docker compose up --build --wait`. Pour Topology construire d’abord avec `docker compose build --build-arg AIS_PROFILE=topology api` puis démarrer avec `docker compose up --no-build --wait`. Vérifier `GET /v1/health` pour le processus, `GET /v1/ready` pour la révision de base et `GET /v1/capabilities` avec X-API-Key pour la connexion authentifiée. Les clés et les données de l’organisation sont provisionnées par l’opérateur. Le point d’entrée API applique les migrations. Conserver un rôle applicatif PostgreSQL sans privilège de contournement RLS.

Dans les sources client, installer le SDK avec `python -m pip install ./sdk/python`. Sous TypeScript, utiliser `npm ci --ignore-scripts` puis `npm run build` dans sdk/typescript. Fournir AIS_API_URL et AIS_API_KEY au seul processus consommateur. Pour MCP stdio, lancer `python -m ais_client.mcp`, puis appeler tools/list et utiliser les schémas annoncés. Les profils distants multi-utilisateurs exigent une intégration opérateur. Les tests utilisent des identités synthétiques.

```python
import os
from ais_client import Client
with Client(os.environ["AIS_API_URL"], os.environ["AIS_API_KEY"]) as client:
    print(client.capabilities())
```

## Opérations

Le schéma de référence est schemas/openapi.json. Préfixer les routes par /v1. Les modules sont sélectionnés individuellement. Les requêtes abouties consomment les unités de quota configurées. La découverte des droits et les relectures reconnues par le serveur sont exclues. Les tarifs restent simulés.

| Module | Premier appel | Décision et limite |
| --- | --- | --- |
| verify | POST /verify/prepare | Fixer révision, empreintes et observateur. Observer, finaliser, puis vérifier le certificat et sa révocation. Le journal runtime décrit les faits observés. Le contrôle préventif est interne. |
| audit | POST /audit/prepare | Préengager population, consentement et risque, puis démarrer le tirage. Les critiques nécessitent des preuves individuelles. Option strata par groupe avec items, tolerance entière et risk décimal sous forme de chaîne. Partition complète hors critiques. Le profil signé v5 vérifie le risque et les résultats par strate. La partition des objets est engagée par le périmètre signé. |
| transfers | POST /transfers/export | Exporter le DAG et les versions. Importer puis revalider. Packet.consume exige un snapshot et une fonction renvoyant pour chaque tâche autorisée la liste de ses parents observés indépendamment. Omettre toute tâche incertaine ou contradictoire. Utiliser uniquement les octets retournés. |
| independence | POST /independence/analyze | Examiner selected, unknown, lower et upper. Les origines sont déclaratives. |
| topology | POST /topology/solve | Vérifier status et solver_status, contraintes et écart avant exécution. La frontière multi-délais est disponible en Python serveur. |
| sync | POST /sync | Mémoriser request_id et held. Pour renouveler un bail actif, fournir epochs par libellé, puis conserver les nouveaux epochs. Pour libérer, présenter les derniers epochs délivrés à ce processus. |

Exemple de renouvellement Sync avec le SDK Python, pour un client déjà membre et une réservation dont il détient le reçu.

```python
from uuid import uuid4
epochs = {entry["resource"]: entry["epoch"] for entry in receipt["held"]}
request_id = uuid4().hex
renewed = client.sync("reserve", request_id=request_id, workspace=receipt["workspace"],
                      resources=list(epochs), epochs=epochs, lease_seconds=600)
```

Réessayer une commande idempotente avec le même identifiant et la même charge. Un reçu historique ne prolonge aucun droit. Sur 409 vérifier version, bail et état. Sur 401/403 vérifier identité et module. Sur 422 comparer la charge au schéma. Sur 429 respecter Retry-After. Sur 503 vérifier PostgreSQL, solveur et configuration de signature. Un timeout d’effet externe impose une réconciliation.

## Exploitation et contribution

Limiter CPU, RAM et débit en fonction des mesures locales. Suivre latences, refus, files et erreurs de base. Les traces OpenTelemetry sont disponibles via SUITE_TRACE_CONSOLE. Sauvegarder la base via pg_dump au format custom sur stockage privé et sauvegarder le trousseau de signature séparément. Restaurer via pg_restore dans une base neuve isolée, valider révision Alembic, permissions, comptages et vérification des certificats avant bascule.

Dans le dépôt complet, lire docs/quickstart.md, api-reference.md, sdks.md, mcp.md et self-hosting.md du répertoire docs. Utiliser une base dédiée avec suffixe _test pour TEST_DATABASE_URL. Exécuter `python -m pytest`, `npm test --workspace sdk/typescript` et les vérifications de schémas avant revue. Les exemples et mesures du pilote sont dans research/finalization. Toute nouvelle garantie exige des hypothèses et un test indépendant.
