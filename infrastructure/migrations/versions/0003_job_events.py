"""Scope event retries to a single mission. Preserve every event and its ordinal."""

from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade():
    # Build the replacement constraint before swapping, inside the Alembic transaction.
    op.execute("CREATE UNIQUE INDEX events_job_key ON events (org,source,job,id)")
    op.execute(
        "ALTER TABLE events DROP CONSTRAINT events_pkey, ADD CONSTRAINT events_pkey PRIMARY KEY USING INDEX events_job_key"
    )


def downgrade():
    raise RuntimeError("The same event ID may now occur in multiple jobs")
