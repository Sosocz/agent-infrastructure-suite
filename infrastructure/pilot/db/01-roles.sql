-- Runs once, on an empty database. Four logins, none of them superuser: the migrator owns the tables, the API
-- only uses them, the backup reads every organization, the monitor reads statistics.
\set owner_pw `cat /run/secrets/db_owner`
\set runtime_pw `cat /run/secrets/db_runtime`
\set backup_pw `cat /run/secrets/db_backup`
\set monitor_pw `cat /run/secrets/db_monitor`
CREATE ROLE suite LOGIN PASSWORD :'owner_pw' NOSUPERUSER NOBYPASSRLS;
CREATE ROLE ais_runtime LOGIN PASSWORD :'runtime_pw' NOSUPERUSER NOBYPASSRLS NOINHERIT;
CREATE ROLE ais_backup LOGIN PASSWORD :'backup_pw' NOSUPERUSER BYPASSRLS IN ROLE pg_read_all_data;
CREATE ROLE ais_monitor LOGIN PASSWORD :'monitor_pw' NOSUPERUSER NOBYPASSRLS IN ROLE pg_monitor;
REVOKE ALL ON DATABASE suite FROM PUBLIC;
GRANT CONNECT ON DATABASE suite TO suite, ais_runtime, ais_backup, ais_monitor;
GRANT USAGE, CREATE ON SCHEMA public TO suite;
-- A stuck request must not hold locks or connections for ever.
ALTER ROLE ais_runtime SET statement_timeout = '60s';
ALTER ROLE ais_runtime SET lock_timeout = '20s';
ALTER ROLE ais_runtime SET idle_in_transaction_session_timeout = '120s';
