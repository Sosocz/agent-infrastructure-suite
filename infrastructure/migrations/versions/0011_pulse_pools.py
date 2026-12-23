"""Consented, revocable pooling of prospective Pulse trial counts between organizations.

Another organization's consent and counts are visible only while both organizations name
each other in the same pool and the other side has not revoked: enforced by the database.
Cells hold only counts per arm and stratum, never items, evidence or sessions.
"""

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

CURRENT = "current_setting('suite.org',true)"


def upgrade():
    op.execute("""
    CREATE TABLE pulse_pool_consents (
        org text NOT NULL REFERENCES organizations,
        pool text NOT NULL CHECK (pool ~ '^[a-f0-9]{64}$'),
        trial text NOT NULL,
        min_contributors integer NOT NULL CHECK (min_contributors BETWEEN 2 AND 64),
        consented_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        revoked_at timestamptz,
        PRIMARY KEY(org, pool)
    );
    CREATE TABLE pulse_pool_partners (
        org text NOT NULL,
        pool text NOT NULL,
        partner text NOT NULL,
        PRIMARY KEY(org, pool, partner),
        CHECK (partner <> org),
        FOREIGN KEY(org, pool) REFERENCES pulse_pool_consents ON DELETE CASCADE
    );
    CREATE TABLE pulse_pool_cells (
        org text NOT NULL,
        pool text NOT NULL,
        arm text NOT NULL,
        stratum text NOT NULL,
        units integer NOT NULL CHECK (units >= 0),
        successes integer NOT NULL CHECK (successes >= 0),
        failures integer NOT NULL CHECK (failures >= 0 AND successes + failures <= units),
        PRIMARY KEY(org, pool, arm, stratum),
        FOREIGN KEY(org, pool) REFERENCES pulse_pool_consents ON DELETE CASCADE
    );
    """)
    for table in ("pulse_pool_consents", "pulse_pool_partners", "pulse_pool_cells"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY tenant ON {table}
            USING (org = {CURRENT}) WITH CHECK (org = {CURRENT})""")
    # A partner sees only the row naming it, never the rest of the list.
    op.execute(f"""CREATE POLICY named_partner ON pulse_pool_partners FOR SELECT
        USING (partner = {CURRENT})""")
    # Another organization's consent is visible only if both name each other in this pool.
    # Revoking deletes the partner rows, so a revoked side sees and shows nothing.
    op.execute(f"""CREATE POLICY mutual_consent ON pulse_pool_consents FOR SELECT
        USING (revoked_at IS NULL
          AND EXISTS (SELECT 1 FROM pulse_pool_partners p WHERE p.org = pulse_pool_consents.org
                      AND p.pool = pulse_pool_consents.pool AND p.partner = {CURRENT})
          AND EXISTS (SELECT 1 FROM pulse_pool_partners q WHERE q.org = {CURRENT}
                      AND q.pool = pulse_pool_consents.pool
                      AND q.partner = pulse_pool_consents.org))""")
    op.execute("""CREATE POLICY mutual_consent ON pulse_pool_cells FOR SELECT
        USING (EXISTS (SELECT 1 FROM pulse_pool_consents c
                       WHERE c.org = pulse_pool_cells.org AND c.pool = pulse_pool_cells.pool))""")


def downgrade():
    raise RuntimeError("Forward only")
