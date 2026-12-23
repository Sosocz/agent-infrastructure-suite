# Reproduire T72-C3

Exécuter depuis la racine du dépôt sous Windows avec l’environnement de développement AIS déjà installé. Python 3.13, PG 17.12 local, MCP stable, OR-Tools, Git, Node et compilation TypeScript existante. [Versions et empreintes initiales](baseline.json). Configurer TEST_DATABASE_URL hors dépôt pour une base dédiée neuve sur 127.0.0.1 nommée ais_c3_t72_test. Utiliser uniquement des identités jetables. PostgreSQL n’est jamais celui de l’équipe. Les scripts écrivent leurs nouvelles sorties en création exclusive. Choisir un suffixe neuf à chaque répétition.

```powershell
$env:PYTHONPATH = 'sdk/python;.'
$env:DATABASE_URL = $env:TEST_DATABASE_URL
$env:PYTHONUTF8 = '1'
$env:AIS_TEST_NODE_VERIFY = '1'
python -m pytest -q tests/api/test_agent_team.py tests/api/test_agent_team_continuity.py tests/api/test_release_fence.py tests/api/test_transfer_resume.py tests/api/test_transfer_evidence.py tests/api/test_capture_scope.py tests/api/test_team_enrollment.py tests/api/test_sync_team.py tests/api/test_t72_provider.py tests/api/test_t72_cooperative.py tests/api/test_t72_billing.py tests/api/test_oauth_tenants.py tests/api/test_verify_runtime.py tests/independent/test_relay_select.py tests/independent/test_rotation_order.py tests/independent/test_sync_lifecycle_c3.py tests/independent/test_sync_fencing.py tests/independent/test_sync_extensions.py tests/independent/test_t72_c2_billing.py tests/independent/test_t72_c2_verify.py tests/independent/test_t72_c2_oauth.py
python -m pytest -q tests/independent/test_t72_c2_sampling.py tests/independent/test_t72_c2_campaign.py tests/independent/test_t72_c2_certificates.py tests/api/test_t72_native.py research/finalization/c3/test_runner.py tests/api/test_capture.py
python research/finalization/measure.py new-sample
python research/finalization/c3/paired_client.py new-client
python research/finalization/c3/coordination.py new-races
python research/finalization/c3/handoffs.py ia-rapide-9b:latest new-pairs
python research/finalization/c3/operations.py new-operations
python research/finalization/c3/matrix.py
python research/finalization/c3/archives.py
```

Le test Git initialise un répertoire temporaire sans commit. Le fournisseur factice écoute uniquement sur une boucle locale éphémère. Le modèle Ollama doit être installé localement. Le lanceur désactive le cloud, ne télécharge rien et arrête son propre processus. Les scripts pairés ne touchent pas aux identifiants réels. operations.py utilise les 12 paires locales conservées dans paired.jsonl. Les nouvelles sorties changent de temps et de clés synthétiques. Le comparateur de client importe exclusivement la version historique de Team dont le SHA initial est vérifié. Les résultats attendus sont détaillés dans [les validations](../VALIDATION-REPORT.md). Les fichiers vides handoffs.jsonl et coordination.jsonl proviennent de deux essais interrompus avant le premier enregistrement. Utiliser paired.jsonl et races.jsonl. Le premier essai nécessitait une racine absolue. Le second a été corrigé pour lire le curseur depuis inbox.

## Exemple SDK de reprise opérationnelle

Voir [test_runner.py](test_runner.py) pour un cas exécutable. Le producteur contrôlé indexe un répertoire de travail privé et neuf. Les recettes viennent du runner. Le manifeste exporté est vérifié séparément. Le service d’autorisation enregistre le SHA de la trace qu’il reçoit directement du runner de confiance. Il conserve également l’identifiant Transfer, la révision et la politique. Il ne doit pas dériver ces ancrages d’un paquet fourni par le modèle.

```python
from integrations.transfer.resume import run_index, resume_index
from integrations.transfer.capture import capture, fingerprint
from integrations.transfer.evidence import policy_digest

trace = run_index(root, recipes, git=True)
row = producer.transfers.export(capture(root, plan, git=True).manifest)
# À conserver par l’autorité, hors des données proposées par le modèle.
pin = {
    "transfer": row["id"], "revision": row["manifest_sha256"],
    "trace": fingerprint(trace), "policy": policy_digest(goals, mandatory),
}

def authority():
    return pin | {"allowed": current_authorized_tasks()}

result = resume_index(reader, root, plan, trace, authority, goals, mandatory, 8192, git=True)
```

Le lecteur utilise un snapshot immuable et un client habilité à revalider. Dans cet exemple, pin est une référence de confiance liée à la session. En exploitation, charger la révision, le catalogue actif, l’identité et les droits depuis l’autorité courante à chaque appel. Exclure les tâches contradictoires, ambiguës ou dont la couverture n’est pas attestée. Un changement du droit ou des ancrages interrompt la remise. Une révocation postérieure ne retire pas les octets déjà transmis. Les entrées Git doivent être suivies à l’index. Sans Git, seules les empreintes des fichiers identifient les versions locales. Les archives ne sont jamais extraites. Le runner accepte des sources texte, calcule des comptes de mots et agrège les parents vérifiés.

Pour un autre consommateur de ces index, appeler resume avec execute recevant uniquement une vue en lecture seule des octets validés. Packet.lines et Packet.check restent des interfaces historiques de préparation ou de vérification documentaire. Elles ne constituent aucune autorisation de réemploi. Les sorties de modèle et les décisions externes doivent être contrôlées séparément. Un scénario externe exige le protocole Verify.

## Interpréter les traces

Les rapports XML red, scope-red et stale-red conservent les échecs initiaux attendus. Les douze erreurs de collecte initiales du nouveau consommateur signalaient l’absence du module. Les deux échecs Sync, la lecture supplémentaire avant filtrage et la soumission par une ancienne instance sont des reproductions fonctionnelles. regression, cross, scope, git, native et certificates sont les preuves après intervention. Les décomptes par fichier dans la matrice n’impliquent aucune couverture de branche.

Le client Team mémorise les epochs reçus par instance. Une nouvelle instance peut reprendre le journal local. Deux processus qui héritent délibérément du même bail actif ne deviennent pas deux identités distinctes. Le verrou de fichier protège la mise à jour du journal. Les refus de jonctions concernent le chemin client sous la racine du projet. Les clients bruts ne disposent que de libellés, et le hook ne bloque pas les commandes shell. Les baux ne verrouillent pas le système de fichiers.

## Contrôles complémentaires

```powershell
python research/finalization/c3/interruptions.py new-stops
python -m pytest -q tests/independent/test_t72_c2_sync.py tests/independent/test_t72_c2_transfer.py tests/independent/test_t72_c2_engines.py
python research/finalization/c3/summarize.py
```

[stops.jsonl](stops.jsonl) ne contient aucune inférence. Codes de terminaison 51 avant journal complet et 52 après synchronisation de la trace du runner. Les arrêts sont provoqués uniquement dans les sous-processus de test. L’ancrage reçu par la voie du producteur est distinct du manifeste. Sept conditions combinent arrêt, mutation d’une entrée ou d’un artefact, révocation, omission d’une dépendance ou présence d’un effet externe. Les libellés de scénario servent à établir l’oracle et ne sont pas transmis aux algorithmes.

[summarize.py](summarize.py) filtre paired.jsonl par case et races.jsonl par la présence de task ou de workers. Le fichier operations.json contient vingt paires par produit étudié. Les erreurs sont calculées sur les ensembles complets. Un seul scénario peut comporter plusieurs accords indus. Temps en millisecondes après conversion des mesures brutes en nanosecondes. Les chiffres financiers restent inconnus.
