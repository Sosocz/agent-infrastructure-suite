"""Order new observations inside the row-locked mission without rewriting old events."""

from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade():
    # NULL keeps historical rows in the exact former order, ahead of all new rows.
    op.execute("CREATE SEQUENCE suite_event_order")
    op.execute("ALTER TABLE events ADD COLUMN ordinal bigint")
    op.execute("ALTER SEQUENCE suite_event_order OWNED BY events.ordinal")
    op.execute("ALTER TABLE events ALTER COLUMN ordinal SET DEFAULT nextval('suite_event_order')")
    op.execute("CREATE UNIQUE INDEX events_in_order ON events(org,job,ordinal)")


def downgrade():
    raise RuntimeError("Event order is permanent")
