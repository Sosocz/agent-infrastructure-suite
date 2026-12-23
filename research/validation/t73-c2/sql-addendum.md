# T73-C2 SQL immutability addendum

This review supplements the 114-test report without changing its submitted text or historical snapshot. Codex1 supplied migration 0009. Codex3 supplied a separate service-role fixture. Codex2 independently executed them on ais_c2_t72_test and inspected the implementation.

[Eight cases](sql-tests.xml) pass with zero failures and zero skips. Seven [independent trigger tests](../../../tests/independent/test_t73_c2_journal.py) cover body and identity mutation, changing the journal kind, deletion, ON CONFLICT DO UPDATE, MERGE and converting an ordinary resource to a journal row. The SQLSTATE is 42501 with economic_journal_immutable. Ordinary resources still update. These seven tests run as the local migrator owner and establish the trigger's ordinary-DML behavior.

The additional [Codex3 test](../../../tests/api/test_c3_service_role.py) was replayed independently with a newly created LOGIN on the C2 PostgreSQL instance. The test verifies current_user=session_user, inequality to the table owner, no superuser and no BYPASSRLS. No membership in the migrator role is granted. That login can reserve and mark a synthetic operation unknown. Journal mutation, deletion, reclassification, disabling triggers, TRUNCATE and SET ROLE to the migrator all fail with 42501. A foreign tenant's rows are invisible under the tested tenant setting.

The first independent replay failed before the immutability assertions because SELECT alone did not authorize SELECT FOR SHARE on api_keys. Codex3 added UPDATE(name), restricted to the display-name column, for the key-row lock. A malformed literal in the test was also replaced with jsonb_build_object. The corrected test passed. The permission check and row lock were retained.

The migration adds BEFORE UPDATE triggers for either OLD.kind or NEW.kind equal to economic_entry, and BEFORE DELETE for OLD.kind. It grants no elevated privilege and refuses downgrade. It makes no retroactive alteration of the existing journal. A trusted database owner can still disable triggers or truncate its own tables. The required runtime property is an actually separate nonowner service login. This test provisions that narrow test login. It does not migrate all deployment profiles to that role.

The runtime registry keeps its existing operational limits. Reconstructing a coherent journal prefix does not prove that no suffix was lost in a restore. The independent recovery fence protects its recorded Verify operation identities under the operator procedure. The current economic reservation functions are not coupled to the cooperative connector. Neither a reservation, an internally coherent balance nor this SQL trigger grants an external execution permission or proves a global spending cap.

The exact migration, fixture and result hashes are retained in [sql-review.json](sql-review.json). No existing role, key, database or personal file was deleted.
