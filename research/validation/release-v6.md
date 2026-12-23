# F-V6-01 · Independent PostgreSQL reproduction

Local archive agent-infrastructure-suite - Copie.zip, 27,076 entries, SHA-256
8bd5e1ccfff9a5872773c87de5b12085e5e0c2589509005f334242c2ed408f21.
The report names Copie(2).zip without a digest. Binary equality cannot be established.
The archived OpenAPI file contains 109 paths and 115 HTTP operations. Only two audited modules
and four dependency inventory files were read into an isolated test directory. No archived database,
credentials or installed environment was used. Never distribute the original ZIP.

The supplied ais_v6_checks.py (SHA-256 de4b2f424c05ba1cad0bec0c55793b1238e093b2fd8e6f41070a46bb1847e3c8)
reported 500 improvements, summed upper slack 2141 to 192. With the archived module, its mock accepted
a delayed release. The corrected module returned 409. The report's selected 141 tests were also exercised
with Windows and OR-Tools available. During the local dependency upgrade 140 passed and one inventory check
failed on the changed lock. The three inventory tests passed separately on the archived locks and notices.
This is a split comparison using the current checkout, not a byte-identical reconstruction of the original environment.

## Regression

Use a disposable PostgreSQL database ending in _test. Set DATABASE_URL and TEST_DATABASE_URL to its URL.
Run python -m pytest tests/independent/test_release_v6.py from the repository root.
For the original behavior run the parameter case True with the reviewed archived backend/modules/sync.py
first on backend.modules.__path__ in a separate Python process before importing backend.main.
The original module SHA-256 was c1fd85f099c5e7ccbaf84536526e9cdae8036e765ddb228761e27ff31d2d15c2.

Two HTTP clients use one identity. Acquire a and z at epoch 1. Prepare a release but delay its first delivery.
Expire z using the database clock and reacquire it at epoch 2. With the archived module the delayed legacy
release returned 200 and both reservations disappeared. With T49 both the missing token and stale token
returned 409, leaving a at 1 and z at 2. Releasing with the exact current map then succeeded.
Further checks cover a new renewal while live, rejection of the old token, a lost release response, an exact
replay after reacquisition and conflicting reuse of the request ID. All three tests passed under the updated
renewal rule. Each fresh reservation advances the epoch. An identical idempotent retry preserves it.

The regression uses a local test database and the application through TestClient. The permanent service
must load matching server and client versions together. A record in Sync does not enforce OS file access.
