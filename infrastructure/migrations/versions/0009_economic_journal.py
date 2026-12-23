"""Protect economic journal rows from mutation through ordinary DML."""

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    CREATE FUNCTION reject_economic_journal_mutation() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION USING
            ERRCODE = '42501', MESSAGE = 'economic_journal_immutable';
    END;
    $$;

    CREATE TRIGGER economic_journal_no_update
    BEFORE UPDATE ON resources
    FOR EACH ROW
    WHEN (OLD.kind = 'economic_entry' OR NEW.kind = 'economic_entry')
    EXECUTE FUNCTION reject_economic_journal_mutation();

    CREATE TRIGGER economic_journal_no_delete
    BEFORE DELETE ON resources
    FOR EACH ROW
    WHEN (OLD.kind = 'economic_entry')
    EXECUTE FUNCTION reject_economic_journal_mutation();
    """)


def downgrade():
    raise RuntimeError("Forward only")
