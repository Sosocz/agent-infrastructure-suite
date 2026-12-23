# Exécution du banc C3

Depuis la racine AIS, environnement de développement verrouillé déjà installé. Python 3.13, PostgreSQL 17.12 local, cryptography et psycopg existants. Aucune dépendance ajoutée. Utiliser uniquement une base jetable appartenant au banc. Les scripts vérifient le nom ais_c3_astra_test et l’hôte loopback.

```powershell
$env:PYTHONPATH = 'sdk/python;.'
$env:DATABASE_URL = $env:TEST_DATABASE_URL
python -m alembic upgrade head
# Pour le test LOGIN non propriétaire, configurer TEST_ADMIN_DATABASE_URL\n# sur la même base de test, avec un administrateur local autorisé.\npython -m pytest -q tests/api/test_c3_economic_reservations.py tests/api/test_c3_recovery.py tests/api/test_t72_provider.py tests/api/test_t72_cooperative.py tests/api/test_verify_runtime.py tests/api/test_capture_scope.py tests/api/test_transfer_resume.py tests/api/test_agent_team_continuity.py tests/independent/test_t73_c2_economics.py tests/independent/test_t73_c2_recovery.py tests/independent/test_t72_c2_sync.py tests/api/test_modules.py tests/test_math.py tests/api/test_c3_service_role.py tests/independent/test_t73_c2_journal.py
python research/finalization/c3-infrastructure/http_measure.py nouvelle-serie
python research/finalization/c3-infrastructure/economics_measure.py
$env:AIS_C3_BACKUP_POINT = 'prepared'
python research/finalization/c3-infrastructure/recovery.py
```

http_measure.py accepte un suffixe neuf. Les autres scripts refusent d’écraser leur résultat existant. Configurer un dossier de sortie neuf avant répétition. recovery.py est un banc opérateur spécifique au cluster de test C3, port 55973. Il lit ses paramètres privés dans .local/c3-astra/db.url et le secret du cluster de test dans .local/c3-t72/private. Ces fichiers restent exclus des distributions. Il ne doit pas servir à restaurer une base métier ou l’équipe. Le support de l’ancre, du registre d’effet et des fixtures de signature est hors de l’image PostgreSQL copiée.

L’application du banc est celle d’AIS. Le middleware ajouté uniquement au processus de mesure renvoie nombre de requêtes SQL et PID serveur. Aucun endpoint ni code de produit modifié pour mesurer. Les mesures de CPU et RSS utilisent les API Windows. Le banc arrête son serveur local à la sortie.

Les références Astra sont les ZIP épinglés dans references.json. Lire d’abord 00-REPRISE/CONTRAT-TRANSVERSAL.md et FILES-CODEX.md du MASTER. Les résultats V6 n’ont pas été intégrés dans les moteurs C3.