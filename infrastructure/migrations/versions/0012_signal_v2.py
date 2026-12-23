"""Normalized, immutable Signal events and tenant-local current indexes/cursors."""

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    CREATE TABLE signal_events (
        org text NOT NULL,
        feed text NOT NULL,
        feed_kind text NOT NULL DEFAULT 'signal_v1' CHECK (feed_kind = 'signal_v1'),
        seq bigint NOT NULL CHECK (seq BETWEEN 1 AND 9007199254740991),
        event_id text NOT NULL,
        kind text NOT NULL CHECK (kind IN ('fact','authority')),
        received_at_us bigint NOT NULL,
        publisher text NOT NULL,
        fact text,
        previous_version text,
        version text,
        observed_at text,
        ttl_seconds bigint,
        present boolean,
        coverage_complete boolean,
        invalidated boolean,
        previous_publisher text,
        PRIMARY KEY(org,feed,seq),
        FOREIGN KEY(org,feed_kind,feed) REFERENCES resources (org,kind,id),
        CHECK ((kind='fact' AND fact IS NOT NULL AND version IS NOT NULL
                AND observed_at IS NOT NULL AND ttl_seconds IS NOT NULL
                AND ttl_seconds BETWEEN 1 AND 1000000000000
                AND present IS NOT NULL AND coverage_complete IS NOT NULL
                AND invalidated IS NOT NULL AND previous_publisher IS NULL)
            OR (kind='authority' AND fact IS NULL AND previous_version IS NULL
                AND version IS NULL AND observed_at IS NULL AND ttl_seconds IS NULL
                AND present IS NULL AND coverage_complete IS NULL
                AND invalidated IS NULL AND previous_publisher IS NOT NULL))
    );
    CREATE INDEX signal_event_identity ON signal_events(org,feed,event_id,seq);
    CREATE UNIQUE INDEX signal_event_history ON signal_events(org,feed,fact,seq DESC);
    CREATE VIEW signal_event_records WITH (security_invoker=true) AS
        SELECT org,feed,seq,event_id,fact,
            jsonb_build_object('seq',seq,'kind',kind,'event_id',event_id,
                               'received_at_us',received_at_us,'publisher',publisher)
            || CASE WHEN kind='fact' THEN
                jsonb_build_object('fact',fact,'previous_version',previous_version,
                    'version',version,'observed_at',observed_at,'ttl_seconds',ttl_seconds,
                    'present',present,'coverage_complete',coverage_complete,
                    'invalidated',invalidated)
               ELSE jsonb_build_object('previous_publisher',previous_publisher) END AS body
        FROM signal_events;
    CREATE TABLE signal_latest (
        org text NOT NULL,
        feed text NOT NULL,
        fact text NOT NULL,
        seq bigint NOT NULL,
        PRIMARY KEY(org,feed,fact),
        FOREIGN KEY(org,feed,fact,seq) REFERENCES signal_events(org,feed,fact,seq)
    );
    CREATE TABLE signal_cursors (
        org text NOT NULL,
        feed text NOT NULL,
        feed_kind text NOT NULL DEFAULT 'signal_v1' CHECK (feed_kind = 'signal_v1'),
        consumer text NOT NULL REFERENCES api_keys(id),
        cursor bigint NOT NULL CHECK (cursor BETWEEN 0 AND 9007199254740991),
        PRIMARY KEY(org,feed,consumer),
        FOREIGN KEY(org,feed_kind,feed) REFERENCES resources(org,kind,id)
    );
    """)
    for table in ("signal_events", "signal_latest", "signal_cursors"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY tenant ON {table}
          USING (org=current_setting('suite.org',true))
          WITH CHECK (org=current_setting('suite.org',true))""")


def downgrade():
    raise RuntimeError("Forward only")
