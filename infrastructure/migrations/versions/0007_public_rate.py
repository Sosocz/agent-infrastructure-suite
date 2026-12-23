"""Shared pre-authentication counters. No raw address or user identifier."""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    CREATE TABLE public_rate (
        bucket int PRIMARY KEY CHECK (bucket BETWEEN -1 AND 65535),
        window_start bigint NOT NULL,
        requests integer NOT NULL CHECK (requests > 0)
    );
    """)


def downgrade():
    raise RuntimeError("Forward only")
