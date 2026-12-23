"""Platform public keys and tenant-local short request windows."""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    CREATE TABLE issuer_keys (
        ring text NOT NULL,
        kid text NOT NULL CHECK (kid ~ '^[0-9a-f]{64}$'),
        public_key text NOT NULL CHECK (public_key ~ '^[0-9a-f]{64}$'),
        state text NOT NULL CHECK (state IN ('active','retired','revoked')),
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        ended_at timestamptz,
        PRIMARY KEY (ring,kid),
        CHECK ((state='active') = (ended_at IS NULL))
    );
    CREATE UNIQUE INDEX issuer_active ON issuer_keys(ring) WHERE state='active';
    CREATE TABLE request_rate (
        org text NOT NULL REFERENCES organizations,
        subject text NOT NULL,
        window_start bigint NOT NULL,
        requests bigint NOT NULL CHECK (requests > 0),
        PRIMARY KEY (org,subject)
    );
    ALTER TABLE request_rate ENABLE ROW LEVEL SECURITY;
    ALTER TABLE request_rate FORCE ROW LEVEL SECURITY;
    CREATE POLICY tenant ON request_rate USING (org=current_setting('suite.org',true))
        WITH CHECK (org=current_setting('suite.org',true));
    """)


def downgrade():
    raise RuntimeError("Forward only")
