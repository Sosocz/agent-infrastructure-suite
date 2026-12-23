# DNS agentique interdomaines — découverte A2A

Le SDK AIS résout les cartes publiques A2A (versions 0.3 et 1.0) à l'URI
standard `/.well-known/agent-card.json`. Le projet A2A est disponible sous
licence Apache 2.0. Ce raccord utilise HTTPX existant et sélectionne les champs
de découverte. Le transport des missions, la signature JWS et la
canonicalisation JCS restent des responsabilités du SDK A2A officiel.

```python
from ais_client.a2a_discovery import discover_agent, resolve_agents

card = discover_agent(
    "https://agent.example.org",
    skill_id="research",
    # Facultatif : digest attendu obtenu par un canal de confiance local.
    expected_sha256=expected_card_sha256,
)

candidates = resolve_agents(
    ["https://first.example.org", "https://second.example.org"],
    skill_id="research",
    workers=4,
)
```

Le client contacte uniquement les origines configurées localement. Pas de
redirection, de proxy d'environnement ni de connexion à un endpoint annoncé.
Une adresse d'endpoint d'une autre origine doit être autorisée explicitement
avec `allowed_endpoint_origins`. Les URLs contenant des identifiants,
paramètres de requête ou fragments sont refusées. HTTPS est obligatoire
sauf test loopback explicitement autorisé. Le JSON est borné et les champs
dupliqués sont refusés. Les descriptions, exemples et valeurs des schémas
de sécurité ne sont pas projetés.
Le délai nominal est vérifié à chaque morceau reçu. Une lecture HTTPX
bloquante peut dépasser cette échéance d'un délai de lecture au plus.

Le résultat `advertised` signifie qu'une carte déclare la compétence et une
interface éligible. Il ne prouve ni disponibilité de l'agent, ni permissions,
ni fiabilité. Une signature annoncée est marquée `unverified`. Un pin SHA-256
vérifie l'identité des octets avec la valeur connue localement. Sans pin,
l'identité de transport dépend de TLS. Toutes les métadonnées restent déclaratives
et non fiables pour une décision automatique.

La résolution d'un ensemble d'origines est bornée en concurrence, déduplique
les origines identiques et conserve un résultat d'indisponibilité pour chaque
échec. Aucune entrée périmée n'est utilisée en secours. Une nouvelle
résolution requiert une nouvelle lecture.

## Connexion Signal et CDN agentique

La carte publique peut être enregistrée volontairement comme artefact existant
lié à un fait Signal, sous réserve que la source soit autorisée à la partager.
Elle est ensuite résolue via le cache existant :

```python
from ais_client.a2a_discovery import resolve_cached_agent

candidate = resolve_cached_agent(
    manager,
    artifact_id,
    feed=trusted_feed,
    fact="public-agent-card",
    origin="https://agent.example.org",
    skill_id="research",
)
```

Le SDK vérifie la portée flux/fait, le digest des octets reçus et la validation
courante du cache. Le cache vérifie le TTL, le détenteur de l'autorité Signal,
les corrections de version et la révocation de clé. Une source devenue
inutilisable ne peut pas produire une référence courante par ce chemin. Le lien
entre l'origine externe et le flux reste une déclaration de l'opérateur et du
publisher. Aucun droit cross-tenant n'est ajouté et aucune permission
d'exécution n'est déduite des cartes.

Sources : [A2A 0.3 — Agent Card](https://a2a-protocol.org/v0.3.0/specification/),
[A2A 1.0 — découverte et signature](https://a2a-protocol.org/v1.0.0/specification/),
[projet et licence Apache 2.0](https://github.com/a2aproject/A2A).
