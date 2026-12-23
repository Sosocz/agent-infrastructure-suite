"""Audit successful console writes without inventing machine credentials."""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    CREATE TABLE console_log (
        org text NOT NULL REFERENCES organizations,
        actor text NOT NULL REFERENCES users(id),
        operation text NOT NULL,
        created_at timestamptz NOT NULL DEFAULT clock_timestamp()
    );
    CREATE INDEX console_by_org ON console_log(org,created_at);
    ALTER TABLE console_log ENABLE ROW LEVEL SECURITY;
    ALTER TABLE console_log FORCE ROW LEVEL SECURITY;
    CREATE POLICY tenant ON console_log USING (org=current_setting('suite.org',true))
        WITH CHECK (org=current_setting('suite.org',true));
    """)


def downgrade():
    raise RuntimeError("Forward only")
