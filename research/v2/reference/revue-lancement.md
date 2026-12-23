# AIS — Revue indépendante et plan de lancement
15 décembre 2026 — archive `agent-infrastructure-suite - Copie.zip`.

## Périmètre et faits vérifiés
Lecture des sources, schémas, coordination et documentation. Extraction sélective sans .local, .git, dépendances installées, caches ni secrets. Aucun changement dans le dépôt Windows. Pas de PostgreSQL, Docker, tests navigateur ni audit de sécurité complet dans cet environnement.

- OpenAPI statique : 86 opérations sur 80 chemins (GET/POST/PATCH/DELETE/PUT).
- 96 tests Python sélectionnés exécutés, 96 réussis (7,54 s dans cet environnement).
- Oracle R15 fourni par Claude : 3 000 cas avec seed 912026, 0 écart (817 proved, 738 refuted, 1 342 continue, 103 certified). Plan : 397 lignes, 0 écart. Nouveaux cas, même oracle de Claude, pas un nouvel oracle indépendant.
- Les 236 tests Python avec PostgreSQL, 7 tests SDK Node, 3 tests de rendu et 24 contrôles portail restent des résultats d'équipe consignés dans `research/integration/saas-validation.md`, non reproduits intégralement ici.
- 12 reçus historiques non reproductibles sur 1 418, selon ce même rapport. `backend/modules/certification.py` interdit l'export signé si replay non concordant; conserver les originaux et tester ce refus. Pas de réécriture rétroactive.

### Reproduction locale des contrôles réalisés
```bash
python -m pytest -o addopts='' -q tests/test_benchmarks.py tests/test_invariants.py tests/test_inventory.py tests/test_math.py tests/test_portability.py tests/test_properties.py tests/test_r11_r12_experimental.py tests/test_r15_audit.py tests/test_r1_extensions.py tests/test_r1_oracles.py tests/test_secondary_properties.py sdk/python/tests/test_client.py tests/independent/test_r14.py
python -m research.validation.oracle_r15_engine 3000 912026
python -m research.validation.oracle_r15_engine plan
```

## Priorités de release — à coordonner avec les IDs existants

| Priorité | Sujet | Responsable proposé | Critère de sortie |
|---|---|---|---|
| P0 avant exposition publique | Archive et secrets | Codex2 + Codex1 | Archive allowlist sans .local, base, PEM, mots de passe, caches, Git ni données de test privées. Secrets réels exposés à renouveler; séparer clés de test et production. |
| P0 | Préproduction réelle | Claude + Codex1 | Démarrage Docker avec volumes isolés, migrations, TLS, smoke, certificat signé et vérifié, redémarrage, sauvegarde/restauration dans un environnement jetable. Aucune destruction de volume existant. |
| P0 | Surface publique | Codex1 + Codex2 | Limitation de débit avant authentification pour inscription, connexion et vérification, budgets ressources/requêtes, tests d'abus bornés, contrôle des logs. |
| P0 pour certification statistique client | Population, indépendance et répétition R15 | Codex2 + Claude | Définir la portée du risque par audit; fixer la version des artefacts avant tirage, vérification indépendante des contenus, interdire les remplacements silencieux. Étudier politique de renouvellement et budget cumulé si garantie multi-audits promise. |
| P0 | Sécurité et licences | Toute l'équipe | Revue des verrous et composants distribués, tests auth et isolation, gestion des clés et révocations, documentation limites. Ne pas traiter une licence copyleft comme interdiction commerciale automatique. |
| P1 | Pilote externe | Claude + Codex1 | Un développeur sans connaissance du dépôt peut créer une mission, utiliser SDK/MCP avec observateur distinct, détecter les omissions, obtenir et vérifier le certificat, exporter les résultats. |
| P1 avant ouverture self-service | Comptes et email | Codex1 | Réinitialisation de mot de passe, renvoi contrôlé des tokens, expiration, file durable, retry et mail de test. |
| P1 avant facturation réelle | Plans et paiement | Codex1 | Prestataire décidé par fondateur; sandbox, webhooks signés et idempotents, états abonnement, réconciliation. Aucun paiement réel autorisé. |
| P1 | R14 et performance | Claude + Codex2 | Fermer la revue R14 ou garder expérimental; tests de charge multi-tenant, p95/p99, coûts, erreurs et mémoire sur une configuration documentée. |

## Points techniques précis

### A — Limites de débit avant authentification
`backend/core.py` et `backend/billing.py` : `billing.admit` est appelé dans les chemins d'autorisation produit/console, après identification. `backend/accounts.py` : signup, login, verify-email n'appellent pas ce limiteur; login possède un verrouillage par email. `infrastructure/preprod/Caddyfile` ne configure pas de limitation avant authentification. Cela ne démontre pas une exploitation en production, mais justifie une barrière avant exposition Internet. Les mots de passe scrypt consomment des ressources: tester de façon bornée sur préprod. Ajouter aussi une politique de récupération de compte: aucune route forgot/reset identifiée dans `accounts.py`/OpenAPI.

### B — R15 : un risque par audit n'est pas un risque global
`backend/sampling.py`, `backend/modules/agent_contract.py`, `backend/missions.py` : le tirage bloque les nouveaux événements agent et les contradictions de labels après le gel; les artefacts physiques externes ne deviennent pas immuables par ce seul mécanisme. `audit_status` expose le seed et les prochains IDs; une vérification authentifiée ne prouve pas l'indépendance réelle de l'observateur. Le théorème suppose une population et des labels fixés avant tirage. Exiger un snapshot/manifest d'empreintes et une politique de nouvelle révision pour les intégrations qui veulent cette assurance.

Expérience : N=100, tolérance=9, vrais défauts=10, alpha=1/20. L'oracle de Claude et la chaîne exacte fournie calculent, pour prior (1,1), risque de certification à tort 12739588907/4327577364110 ≈ 0,2943815 % par audit; sur 20 répétitions indépendantes de la même population, la probabilité d'au moins un faux certificat vaut ≈ 5,72585 %. Avec prior (1,9), risque 13464705607/618225337730 ≈ 2,17796 % par audit, ≈ 35,62248 % sur 20 répétitions indépendantes. Ce n'est pas une violation de la garantie par audit ni une mesure d'abus via l'API. Si la promesse concerne plusieurs audits, la politique doit prendre en charge les répétitions (par exemple allocation alpha_i avec somme <= alpha_global, sous hypothèses appropriées). Ne pas remplacer un résultat négatif par un nouveau tirage sans tracer la révision. Test permanent à ajouter.

```python
from fractions import Fraction as F
from backend.engines.audit import operating_characteristics
from research.validation.oracle_r15_engine import oracle
for a,b in [(1,1),(1,9)]:
    p = operating_characteristics(100,10,lambda t,k:oracle(100,9,F(1,20),t,k,a,b))["certified"]
    print((a,b),p,float(p),float(1-(1-p)**20))
```

### C — Hygiène de distribution
L'archive d'origine (environ 247 Mio) contient .local/db-password, des PEM dans des dossiers de tests et des fichiers de base PostgreSQL, ainsi que .venv, node_modules, .next et .git. Ne pas diffuser cette archive. Les PEM observés sont situés dans les répertoires de tests; aucune clé de production n'est établie. Le .gitignore n'empêche pas une archive manuelle d'inclure ces fichiers. Aucun secret n'est reproduit ici. Mettre un outil d'export allowlist et un contrôle de distribution dans la recette.

### D — Alignement documentation
Le README dit que le système fonctionne dans une préproduction locale, alors que le runbook précise que Docker n'a jamais démarré. Rectifier tant que l'exécution n'est pas démontrée. Ajouter une note sur la vérification hors ligne Python si sa recette est validée. Les rapports locaux ne constituent pas une garantie SLA ni une preuve de performance multi-tenant.

## Décision proposée
GO pour préproduction locale isolée et pilote contrôlé après recette; NO-GO pour exposition publique et encaissement à ce stade. Ne pas ajouter de produit ni ouvrir de nouvelle recherche R16. Prioriser un parcours client complet avec Coverage, Contract, Economics et certificat, tout en conservant les huit modules. Utiliser un modèle local et données synthétiques pour la recette initiale; aucune clé LLM payante requise.

À déposer par l'utilisateur dans `coord/chatgpt.md` ou `research/validation/`, puis faire intégrer les tâches aux registres existants par les trois agents. Ne pas réattribuer un fichier déjà réservé sans accord. Pas de commit, publication, dépense ou déploiement externe sans autorisation.
