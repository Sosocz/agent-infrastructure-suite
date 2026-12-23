"""Tenant-scoped platform credits and isolated payment-test checkout state."""

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    CREATE TABLE billing_wallets (
        org text PRIMARY KEY REFERENCES organizations,
        balance bigint NOT NULL DEFAULT 0 CHECK (balance >= 0),
        granted bigint NOT NULL DEFAULT 0 CHECK (granted >= 0),
        consumed bigint NOT NULL DEFAULT 0 CHECK (consumed >= 0),
        CHECK (balance = granted - consumed)
    );
    CREATE TABLE billing_credit_entries (
        org text NOT NULL REFERENCES organizations,
        id text NOT NULL,
        delta bigint NOT NULL CHECK (delta <> 0),
        product text NOT NULL,
        reference text NOT NULL,
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(org,id)
    );
    CREATE INDEX credit_history ON billing_credit_entries(org, created_at DESC, id);
    CREATE TABLE billing_checkouts (
        org text NOT NULL REFERENCES organizations,
        id text NOT NULL,
        request_id text NOT NULL,
        kind text NOT NULL CHECK (kind IN ('credits','subscription')),
        selection text NOT NULL,
        credits bigint NOT NULL CHECK (credits >= 0),
        amount_micros bigint NOT NULL CHECK (amount_micros >= 0),
        state text NOT NULL DEFAULT 'pending' CHECK (state IN ('pending','paid','declined')),
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(org,id),
        UNIQUE(org,request_id)
    );
    CREATE TRIGGER credit_journal_no_mutation BEFORE UPDATE OR DELETE ON billing_credit_entries
      FOR EACH ROW EXECUTE FUNCTION reject_economic_journal_mutation();
    """)
    for table in ("billing_wallets", "billing_credit_entries", "billing_checkouts"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY tenant ON {table}
            USING (org = current_setting('suite.org',true))
            WITH CHECK (org = current_setting('suite.org',true))""")


def downgrade():
    raise RuntimeError("Forward only")
