"""Self-service accounts: users, memberships, sessions, one-time tokens, plans and usage counters.

Machine access keeps using api_keys. Human access uses sessions. Secrets are stored only as SHA-256
digests (session and one-time tokens) or scrypt hashes (passwords).
"""

from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade():
    op.execute("""
    ALTER TABLE organizations
        ADD COLUMN name text,
        ADD COLUMN plan text NOT NULL DEFAULT 'free',
        ADD COLUMN created_by text;
    ALTER TABLE api_keys
        ADD COLUMN name text,
        ADD COLUMN created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        ADD COLUMN created_by text,
        ADD COLUMN revoked_at timestamptz;
    CREATE TABLE users (
        id text PRIMARY KEY,
        email text UNIQUE NOT NULL CHECK (email = lower(email)),
        password_hash text NOT NULL,
        email_verified_at timestamptz,
        created_at timestamptz NOT NULL DEFAULT clock_timestamp()
    );
    CREATE TABLE memberships (
        org text NOT NULL REFERENCES organizations,
        user_id text NOT NULL REFERENCES users,
        role text NOT NULL CHECK (role IN ('owner','admin','developer','viewer')),
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        PRIMARY KEY (org, user_id)
    );
    CREATE INDEX memberships_by_user ON memberships(user_id);
    CREATE TABLE sessions (
        digest text PRIMARY KEY,
        user_id text NOT NULL REFERENCES users,
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        expires_at timestamptz NOT NULL,
        revoked boolean NOT NULL DEFAULT false
    );
    CREATE INDEX sessions_by_user ON sessions(user_id);
    CREATE TABLE account_tokens (
        digest text PRIMARY KEY,
        purpose text NOT NULL CHECK (purpose IN ('verify_email','invitation')),
        user_id text REFERENCES users,
        org text REFERENCES organizations,
        email text,
        role text,
        created_by text,
        expires_at timestamptz NOT NULL,
        used_at timestamptz
    );
    CREATE TABLE login_failures (
        email text NOT NULL,
        at timestamptz NOT NULL DEFAULT clock_timestamp()
    );
    CREATE INDEX login_failures_recent ON login_failures(email, at);
    CREATE TABLE usage_counters (
        org text NOT NULL REFERENCES organizations,
        period text NOT NULL CHECK (period ~ '^[0-9]{4}-[0-9]{2}$'),
        module text NOT NULL,
        count bigint NOT NULL DEFAULT 0,
        PRIMARY KEY (org, period, module)
    );
    CREATE TABLE plan_changes (
        org text NOT NULL REFERENCES organizations,
        at timestamptz NOT NULL DEFAULT clock_timestamp(),
        plan_from text NOT NULL,
        plan_to text NOT NULL,
        actor text NOT NULL
    );
    """)
    for table in ("usage_counters", "plan_changes"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        condition = "org = current_setting('suite.org',true)"
        op.execute(f"CREATE POLICY tenant ON {table} USING ({condition}) WITH CHECK ({condition})")


def downgrade():
    raise RuntimeError("Forward only")
