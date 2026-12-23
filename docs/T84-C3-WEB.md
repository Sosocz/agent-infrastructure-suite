# Observations HTTP et privées dans le SDK

`ais_client.web_monitor.WebMonitor` publie des observations HTTP à un flux Signal
existant. L'opérateur local configure une URL fixe, le flux, le fait, la durée de
validité et le chemin d'état. Le serveur AIS ne reçoit ni URL de source, ni
identifiants HTTP, ni corps de réponse, ni ETag. Une observation réussie contient
le SHA-256 de la représentation et un identifiant unique de version. Un SHA-256
de données peu diverses peut révéler leur contenu par essais. Pour une observation
privée, utiliser une assertion booléenne fixe.

```python
from ais_client.web_monitor import WebMonitor

monitor = WebMonitor(
    publisher,   # Client SDK, rôle observer, module audit
    feed=feed_id,
    fact="public-page",
    url="https://example.org/resource",
    ttl_seconds=300,
    state_path=".local/page-observation.json",
)
result = monitor.poll()
```

Le connecteur utilise un GET HTTPS, sans redirection et sans proxy d'environnement.
Le HTTP en clair est possible exclusivement pour une adresse loopback et sur
option explicite. Le corps est lu progressivement avec limites de taille et
d'attente. Une observation complète accepte seulement une réponse 200 et une
représentation sans encodage de contenu. Un ETag fort identique sur un 304 permet
de confirmer le digest précédent sans retransférer le corps. Un ETag faible,
absent ou ambigu sur 304 déclenche un GET complet. Les directives no-store et
Vary * empêchent le réemploi du validateur. Le serveur source reste responsable
de l'exactitude des validateurs. La limite d'attente est vérifiée à chaque
morceau reçu, avec les timeouts HTTPX de connexion et de lecture.

Une réponse indisponible, partielle, trop volumineuse ou non autorisée retire
l'observation courante par une publication invalidée. Elle ne constitue pas une
preuve d'absence. La publication ne donne aucun droit d'exécuter.

Le checkpoint est lié à la configuration fixe et conservé localement. Un événement
en attente est écrit avant l'envoi puis rejoué à l'identique si la réponse est
perdue. Le verrou de fichier empêche deux pollers de publier simultanément à
partir du même état. Le remplacement de fichier est atomique, avec fsync des
données et de l'entrée du répertoire sur POSIX. Une perte complète du checkpoint
nécessite une réconciliation du dernier numéro de version. Un conflit d'autorité
ou de version est présenté comme bloqué, sans écrasement de l'observation courante.

## Assertion privée

`ais_client.private_observation.PrivateObserver` évalue un prédicat booléen fixe
autorisé par l'hôte local. Un échec ou une valeur non booléenne est inconnu.
L'identité locale du prédicat doit changer lorsque sa définition change.

```python
from ais_client.private_observation import PrivateObserver, read_private_claim

observer = PrivateObserver(
    publisher, recorder,  # observer audit et manager audit
    feed=feed_id,
    fact="eligibility",
    predicate=approved_local_predicate,
    predicate_id="eligibility-policy-v1",
    state_path=".local/eligibility-observation.json",
)
receipt = observer.poll()
if receipt["status"] == "published":
    verdict = read_private_claim(
        recorder, receipt["artifact_id"], feed=feed_id, fact="eligibility"
    )
```

Le résultat booléen est intentionnellement divulgué. Les données privées brutes,
le code du prédicat et les exceptions restent à la source. Seuls les octets
canoniques de la conclusion sont enregistrés dans le cache. Un timeout après
publication Signal ou après écriture du cache rejoue les deux opérations avec
les mêmes identifiants, sans réinterroger le prédicat. Si l'observation a expiré,
le résultat est inconnu et l'observateur peut renouveler l'observation. La lecture
vérifie l'autorité, le TTL, le digest et l'identité du flux/fait.

Le SDK fournit également les fonctions historiques `publish_private_claim` et
`read_private_claim`. Le premier mode est une publication ponctuelle. Le mode
`PrivateObserver` ajoute une reprise durable. La primitive de checkpoint est
partagée avec SignalFollower.

Les appels sous-jacents utilisent les routes REST Signal/cache et restent
accessibles par les interfaces MCP déjà disponibles. Le connecteur HTTP et le
prédicat restent exécutés par le SDK sur l'hôte autorisé. L'honnêteté de la
source, la confidentialité vis-à-vis d'attaques par observations répétées et
l'autorisation de chercher de nouvelles données restent des politiques de l'hôte.

## Vérification

33/33 tests PostgreSQL ciblés (7 WebMonitor, 5 observations privées, 12 Signal
et verrous, 9 cache). Les tests HTTP utilisent un vrai serveur loopback et des
transports d'essai pour les validateurs faibles, les réponses tronquées ou
volumineuses. Les pertes de réponse après commit sont injectées avant la
reconstruction du connecteur. La révocation de clé est vérifiée.

Mesure `scripts/bench_web_monitor.py`, 20 observations mesurées après 4
échauffements, source stable de 128 KiB. GET complet : 2 621 440 octets de
corps téléchargés. GET conditionnel : 0 octet de corps pendant les 20
révalidations. Le digest et les 24 événements Signal sont vérifiés dans
les deux modes. p50 343,2 → 333,3 ms, p95 407,4 → 409,2 ms sur le PC pendant
les autres travaux. Aucun gain de latence robuste n'est établi. Les mesures
n'incluent pas les en-têtes HTTP/TCP. Aucun appel de modèle ni coût externe.
Résultat : `research/program/results/t84-web-monitor.json`.

Références : [RFC 9110, validateurs HTTP](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.8.3.2),
[RFC 9110, réponse 304](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.4.5),
[RFC 9111, Cache-Control](https://www.rfc-editor.org/rfc/rfc9111.html),
[HTTPX, timeouts](https://www.python-httpx.org/advanced/timeouts/).
