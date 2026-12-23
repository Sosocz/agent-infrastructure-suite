# AIS Pulse — essais prospectifs et mutualisation consentie (T77)

Les essais prospectifs choisissent entre des révisions de modèle à partir de missions **futures**
uniquement. Le résultat est un conseil : `automatic_selection` et `can_execute` valent toujours
`false`. Aucune bascule de modèle n'est effectuée.

## Parcours

1. `POST /v1/audit/pulse/trials` fige le protocole et renvoie `plan_sha256` et `frozen_at_us`.
   Le protocole comprend :
   - les bras (`arms`, bras → révision de modèle) et la référence (`baseline`) ;
   - les strates pondérées selon le mélange de tâches visé ;
   - l'objectif `target_ppm`, le seuil de retrait `retire_below_ppm` et le budget de risque `risk_ppm` ;
   - l'effectif fixe `units_per_stratum` ;
   - la règle de preuve `criterion_sha256` (`null` pour des issues déclarées) ;
   - `ttl_seconds`, `wait_seconds` et `allow_solo`.
2. `POST /v1/audit/pulse/trials/{id}/sessions` rattache une session Pulse stratifiée à son bras. Le
   rattachement n'est accepté que si la session réunit toutes ces conditions :
   - elle est enregistrée **après** le gel ;
   - elle porte le même `protocol_sha256`, la même capacité, la même règle de preuve et la même
     fenêtre de maturation ;
   - elle ne contient **encore aucune preuve**.

   Le choix des sessions comptées ne peut donc pas dépendre de leurs résultats.
3. `GET /v1/audit/pulse/trials/{id}/evaluation[?as_of_us=]` renvoie :
   - les bornes exactes par bras et par strate ;
   - la prédiction pondérée ;
   - la décision : `interim`, `recommend` ou `no_recommendation` ;
   - les bras à retirer et les prochains tests suggérés.

Les issues proviennent des observateurs Pulse existants, avec liaison Verify, révocations et durée
de vie. Ce module les lit sans jamais les écrire.

## Garanties et hypothèses

- **Plan à effectif fixe** : seules les `units_per_stratum` premières unités comptent, dans l'ordre
  figé (rattachement, puis identifiant). Aucune décision n'est prise avant ce seuil : consulter les
  résultats en cours de route ne crée donc pas d'arrêt optionnel.
- **Bornes de Clopper-Pearson exactes** (bilatérales), avec correction de Bonferroni sur le nombre
  de bras × strates. Les bornes sont arrondies vers l'extérieur au ppm.
- **Inconnus** : les issues en attente, inconnues, expirées, révoquées ou contradictoires peuvent
  prendre l'une ou l'autre valeur. La borne basse les compte comme échecs, la borne haute comme
  succès.
- **Recommandation** : un candidat n'est recommandé que si sa borne basse pondérée dépasse à la fois
  la borne haute de la référence et l'objectif.
- **Hypothèse de modèle** : dans un bras et une strate, les unités sont des tirages de Bernoulli
  **indépendants** de même probabilité. L'échangeabilité seule ne suffit pas. Contre-exemple de la
  relecture Codex2 : toutes les unités égales à une même pièce. Les unités corrélées, par exemple
  partageant une fixture ou une exécution, doivent être déclarées comme une seule unité.
- **Prochains tests** : leur allocation est une heuristique (largeur pondérée), pas un plan optimal.
  Elle change l'ordre d'exécution, jamais les unités comptées.

## Mutualisation entre organisations

| Route | Effet |
|---|---|
| `POST .../trials/{id}/pool` `{partners, min_contributors}` | Consentement et instantané des comptes (bras × strate seulement) |
| `POST .../trials/{id}/pool/revoke` | Retrait du consentement et suppression des comptes |
| `GET .../trials/{id}/pool` | Bornes sur la somme des comptes des organisations mutuellement consentantes |

- **Pool** : il est identifié par l'empreinte du protocole figé, hors `request_id`. Deux protocoles
  différents donnent deux pools distincts.
- **Consentement mutuel imposé par PostgreSQL** (migration `0011`, RLS FORCE) : une organisation B
  ne voit le consentement et les comptes de A que si A et B se nomment l'une l'autre dans le même
  pool. Un partenaire ne voit que la ligne qui le nomme, jamais la liste complète des partenaires de
  A. Une révocation supprime les lignes de partenaires et les comptes ; elle prend effet à la
  lecture suivante.
- **Taille minimale** : chaque contributeur fixe `min_contributors`. Ses comptes ne sont additionnés
  que dans un groupe au moins de cette taille.
- **Données transmises** : aucun item, aucune preuve, aucune session ni aucun identifiant
  d'organisation ne sort ; la réponse donne seulement le nombre de contributeurs.

**Limites déclarées** :
- les comptes mis en commun sont des instantanés ;
- on suppose une probabilité de succès commune à tous les contributeurs ;
- on fait confiance aux observateurs des partenaires ;
- un résultat déjà lu ne peut pas être rappelé ;
- deux lectures faites avant et après une révocation révèlent la différence (risque de
  différenciation connu, sans confidentialité différentielle).

## Preuves

- `tests/test_pulse_trial.py`, 15 tests :
  - oracle rationnel exact des queues binomiales ;
  - valeur de référence ;
  - couverture simulée ;
  - absence de décision avant l'effectif fixe ;
  - unités hors échantillon ignorées ;
  - effet du mélange de tâches ;
  - inconnus bornés.
- `tests/api/test_t77_pulse_trial.py`, PostgreSQL, SDK et MCP :
  - session antérieure au gel refusée ;
  - rejeu et conflit ;
  - vue historique ;
  - isolation entre organisations ;
  - refus de la session déjà observée, du protocole différent, de la règle de preuve différente, de
    la maturation différente et de la révision hors bras.
- `tests/api/test_t77_pool.py`, PostgreSQL avec quatre organisations :
  - pool mutuel ;
  - partenaire non mutuel invisible en SQL ;
  - liste des partenaires masquée ;
  - taille minimale respectée ;
  - révocation effective ;
  - écriture pour le compte d'une autre organisation refusée par RLS ;
  - recommandation obtenue seulement en commun : 3 × 6 unités, alors que 6 unités ne suffisent
    pas seules.
