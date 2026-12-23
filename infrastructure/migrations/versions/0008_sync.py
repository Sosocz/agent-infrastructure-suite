"""Durable Sync receipts and a per-workspace message cursor."""

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    CREATE TABLE sync_events (
        org text NOT NULL REFERENCES organizations,
        source text NOT NULL REFERENCES api_keys(id),
        request_id text NOT NULL,
        fingerprint text NOT NULL,
        workspace text NOT NULL,
        op text NOT NULL,
        receipt jsonb NOT NULL,
        seq bigint GENERATED ALWAYS AS IDENTITY,
        recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(org,source,request_id)
    );
    CREATE INDEX sync_messages ON sync_events(org,workspace,seq) WHERE op='send_message';
    ALTER TABLE sync_events ENABLE ROW LEVEL SECURITY;
    ALTER TABLE sync_events FORCE ROW LEVEL SECURITY;
    CREATE POLICY tenant_read ON sync_events FOR SELECT USING (org=current_setting('suite.org',true));
    CREATE POLICY tenant_append ON sync_events FOR INSERT WITH CHECK (org=current_setting('suite.org',true));
    """)


def downgrade():
    raise RuntimeError("Forward only")
