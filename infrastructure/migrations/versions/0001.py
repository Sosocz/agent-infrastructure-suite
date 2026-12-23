"""Organisation accounts, versioned resources and immutable evidence."""

from alembic import op

revision = "0001"
down_revision = None


def upgrade():
    op.execute("""
    CREATE TABLE organizations (id text PRIMARY KEY, created_at timestamptz NOT NULL DEFAULT now());
    CREATE TABLE api_keys (
        digest text PRIMARY KEY, id text UNIQUE NOT NULL, org text NOT NULL REFERENCES organizations,
        role text NOT NULL CHECK (role IN ('manager','agent','observer','reviewer','reader')),
        modules text[] NOT NULL, revoked boolean NOT NULL DEFAULT false
    );
    CREATE TABLE resources (
        org text NOT NULL REFERENCES organizations, kind text NOT NULL, id text NOT NULL,
        body jsonb NOT NULL, version int NOT NULL DEFAULT 1,
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(org,kind,id)
    );
    CREATE INDEX recent ON resources(org,kind,created_at DESC);
    CREATE TABLE events (
        org text NOT NULL REFERENCES organizations, source text NOT NULL REFERENCES api_keys(id),
        role text NOT NULL, job text NOT NULL, id text NOT NULL, body jsonb NOT NULL,
        received_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY(org,source,id)
    );
    CREATE INDEX by_job ON events(org,job,received_at);
    CREATE TABLE usage_log (
        org text NOT NULL REFERENCES organizations, source text NOT NULL REFERENCES api_keys(id),
        operation text NOT NULL, created_at timestamptz NOT NULL DEFAULT clock_timestamp()
    );
    CREATE INDEX by_org ON usage_log(org,created_at);
    """)
    for table in ("resources", "events", "usage_log"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        condition = "org = current_setting('suite.org',true)"
        op.execute(f"CREATE POLICY tenant ON {table} USING ({condition}) WITH CHECK ({condition})")


def downgrade():
    raise RuntimeError("Initial migration is forward only")
