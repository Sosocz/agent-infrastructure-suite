"""Durable conclusion web, verified federation logs and the autonomy permit index."""

from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

TABLES = (
    "web_feeds",
    "web_facts",
    "web_claims",
    "web_branches",
    "web_edges",
    "web_revisions",
    "web_notices",
    "web_cursors",
    "fed_issuers",
    "fed_entries",
    "fed_forks",
)


def upgrade():
    op.execute("""
    CREATE TABLE web_feeds (
        org text NOT NULL,
        web text NOT NULL,
        web_kind text NOT NULL DEFAULT 'conclusion_web_v1' CHECK (web_kind='conclusion_web_v1'),
        feed text NOT NULL,
        feed_kind text NOT NULL DEFAULT 'signal_v1' CHECK (feed_kind='signal_v1'),
        cursor bigint NOT NULL CHECK (cursor >= 0),
        publisher text,
        PRIMARY KEY(org,web,feed),
        FOREIGN KEY(org,web_kind,web) REFERENCES resources(org,kind,id),
        FOREIGN KEY(org,feed_kind,feed) REFERENCES resources(org,kind,id)
    );
    CREATE TABLE web_facts (
        org text NOT NULL,
        web text NOT NULL,
        feed text NOT NULL,
        fact text NOT NULL,
        seq bigint NOT NULL,
        version text,
        state text NOT NULL,
        next_us bigint,
        PRIMARY KEY(org,web,feed,fact),
        FOREIGN KEY(org,web,feed) REFERENCES web_feeds(org,web,feed)
    );
    CREATE INDEX web_facts_due ON web_facts(org,web,next_us) WHERE next_us IS NOT NULL;
    CREATE TABLE web_claims (
        org text NOT NULL,
        web text NOT NULL,
        web_kind text NOT NULL DEFAULT 'conclusion_web_v1' CHECK (web_kind='conclusion_web_v1'),
        claim text NOT NULL,
        status text NOT NULL CHECK (status IN ('supported','contradicted','contested','recheck')),
        statements jsonb NOT NULL,
        rank integer NOT NULL CHECK (rank >= 1),
        weight bigint NOT NULL CHECK (weight >= 1),
        cost bigint NOT NULL CHECK (cost >= 1),
        changed_seq bigint NOT NULL,
        PRIMARY KEY(org,web,claim),
        FOREIGN KEY(org,web_kind,web) REFERENCES resources(org,kind,id)
    );
    CREATE INDEX web_claims_status ON web_claims(org,web,status);
    CREATE TABLE web_branches (
        org text NOT NULL,
        web text NOT NULL,
        claim text NOT NULL,
        branch text NOT NULL,
        revision integer NOT NULL CHECK (revision >= 1),
        author text NOT NULL,
        body jsonb NOT NULL,
        status text NOT NULL
            CHECK (status IN ('supported','contradicted','recheck','withdrawn')),
        PRIMARY KEY(org,web,claim,branch),
        FOREIGN KEY(org,web,claim) REFERENCES web_claims(org,web,claim)
    );
    CREATE TABLE web_edges (
        org text NOT NULL,
        web text NOT NULL,
        parent text NOT NULL,
        claim text NOT NULL,
        branch text NOT NULL,
        PRIMARY KEY(org,web,parent,claim,branch),
        FOREIGN KEY(org,web,claim,branch) REFERENCES web_branches(org,web,claim,branch)
    );
    CREATE INDEX web_edges_child ON web_edges(org,web,claim,branch);
    CREATE TABLE web_revisions (
        org text NOT NULL,
        web text NOT NULL,
        request text NOT NULL,
        claim text NOT NULL,
        branch text NOT NULL,
        revision integer NOT NULL,
        author text NOT NULL,
        at_us bigint NOT NULL,
        body jsonb NOT NULL,
        receipt jsonb NOT NULL,
        PRIMARY KEY(org,web,claim,branch,revision),
        UNIQUE(org,web,request),
        FOREIGN KEY(org,web,claim,branch) REFERENCES web_branches(org,web,claim,branch)
    );
    CREATE TABLE web_notices (
        org text NOT NULL,
        web text NOT NULL,
        seq bigint NOT NULL CHECK (seq >= 1),
        claim text NOT NULL,
        before text,
        after text NOT NULL,
        statements jsonb NOT NULL,
        cause jsonb NOT NULL,
        at_us bigint NOT NULL,
        PRIMARY KEY(org,web,seq),
        FOREIGN KEY(org,web,claim) REFERENCES web_claims(org,web,claim)
    );
    CREATE INDEX web_notices_claim ON web_notices(org,web,claim,seq);
    CREATE TABLE web_cursors (
        org text NOT NULL,
        web text NOT NULL,
        web_kind text NOT NULL DEFAULT 'conclusion_web_v1' CHECK (web_kind='conclusion_web_v1'),
        consumer text NOT NULL REFERENCES api_keys(id),
        cursor bigint NOT NULL CHECK (cursor >= 0),
        PRIMARY KEY(org,web,consumer),
        FOREIGN KEY(org,web_kind,web) REFERENCES resources(org,kind,id)
    );
    CREATE TABLE fed_issuers (
        org text NOT NULL REFERENCES organizations(id),
        issuer text NOT NULL CHECK (issuer ~ '^[0-9a-f]{64}$'),
        root_key text NOT NULL CHECK (root_key ~ '^[0-9a-f]{64}$'),
        active_key text NOT NULL CHECK (active_key ~ '^[0-9a-f]{64}$'),
        policy jsonb NOT NULL,
        state text NOT NULL CHECK (state IN ('active','suspended','equivocated')),
        head_seq bigint NOT NULL CHECK (head_seq >= 0),
        head_hash text,
        head_at_us bigint,
        PRIMARY KEY(org,issuer)
    );
    CREATE TABLE fed_entries (
        org text NOT NULL,
        issuer text NOT NULL,
        seq bigint NOT NULL CHECK (seq >= 1),
        hash text NOT NULL,
        type text NOT NULL CHECK (type IN ('assert','retract','heartbeat','rotate')),
        subject text,
        target text,
        at_us bigint NOT NULL,
        received_us bigint NOT NULL,
        entry jsonb NOT NULL,
        PRIMARY KEY(org,issuer,seq),
        UNIQUE(org,hash),
        FOREIGN KEY(org,issuer) REFERENCES fed_issuers(org,issuer)
    );
    CREATE INDEX fed_entries_subject ON fed_entries(org,subject) WHERE subject IS NOT NULL;
    CREATE INDEX fed_entries_target ON fed_entries(org,target) WHERE target IS NOT NULL;
    CREATE TABLE fed_forks (
        org text NOT NULL,
        issuer text NOT NULL,
        hash text NOT NULL,
        seq bigint NOT NULL,
        entry jsonb NOT NULL,
        detected_us bigint NOT NULL,
        PRIMARY KEY(org,issuer,hash),
        FOREIGN KEY(org,issuer) REFERENCES fed_issuers(org,issuer)
    );
    CREATE INDEX autonomy_permits ON resources(org,(body->>'autonomy'),created_at DESC)
        WHERE kind='autonomy_permit_v1';
    """)
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY tenant ON {table}
          USING (org=current_setting('suite.org',true))
          WITH CHECK (org=current_setting('suite.org',true))""")


def downgrade():
    raise RuntimeError("Forward only")
