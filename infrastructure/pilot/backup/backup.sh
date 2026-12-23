# ais-backup loop|once|prune
# One backup = one dated folder: db.dump.age (encrypted) and manifest.txt. A folder gets its final name only after
# the dump was restored in a temporary PostgreSQL and its rows counted. Nothing readable is written to /backups.
set -eu
set -o pipefail
umask 077
export PGHOST=db PGUSER=ais_backup PGDATABASE=suite
METRICS=/metrics/ais_backup.prom
SCRATCH=/scratch/check

local_pg() { env -u PGPASSWORD PGHOST=/tmp PGUSER=postgres PGDATABASE=suite "$@"; }

metrics() { # result duration bytes
	last=$(sed -n 's/^ais_backup_last_success_timestamp_seconds //p' "$METRICS" 2>/dev/null || true)
	[ "$1" = 1 ] && last=$(date +%s)
	cat >"$METRICS.tmp" <<-EOF
		# TYPE ais_backup_last_success_timestamp_seconds gauge
		ais_backup_last_success_timestamp_seconds ${last:-0}
		# TYPE ais_backup_last_result gauge
		ais_backup_last_result $1
		# TYPE ais_backup_duration_seconds gauge
		ais_backup_duration_seconds $2
		# TYPE ais_backup_bytes gauge
		ais_backup_bytes $3
	EOF
	chmod 644 "$METRICS.tmp"
	mv "$METRICS.tmp" "$METRICS"
}

stop_check() {
	pg_ctl -D "$SCRATCH" -m immediate stop >/dev/null 2>&1 || true
	rm -rf /scratch/check
}

once() {
	PGPASSWORD=$(cat /run/secrets/db_backup)
	export PGPASSWORD
	name=$(date -u +%Y%m%dT%H%M%SZ)
	partial=/backups/.partial
	rm -rf /backups/.partial
	mkdir "$partial"
	stop_check
	initdb -D "$SCRATCH" -U postgres --locale=C --encoding=UTF8 --auth=trust >/dev/null
	pg_ctl -D "$SCRATCH" -w -l /scratch/check.log -o "-c listen_addresses='' -c unix_socket_directories=/tmp -c fsync=off" start >/dev/null
	local_pg createdb -T template0 suite
	# The same bytes go to the encrypted file and to the trial restore.
	mkfifo "$partial/pipe"
	age -R /run/secrets/backup_recipient -o "$partial/db.dump.age" <"$partial/pipe" &
	sealing=$!
	pg_dump -Fc | tee "$partial/pipe" | local_pg pg_restore --no-owner --no-acl --exit-on-error -d suite
	wait "$sealing"
	rm "$partial/pipe"
	{
		echo "format 1"
		echo "created $name"
		echo "schema $(local_pg psql -Atc 'SELECT version_num FROM alembic_version')"
		echo "sha256 $(sha256sum "$partial/db.dump.age" | cut -d' ' -f1)"
		local_pg psql -Atc "SELECT format('SELECT %L, count(*) FROM %I.%I;', 'rows ' || tablename, schemaname, tablename)
			FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename" | local_pg psql -At -F ' '
	} >"$partial/manifest.txt"
	stop_check
	mv "$partial" "/backups/$name"
	bytes=$(stat -c %s "/backups/$name/db.dump.age")
}

prune() { # everything for KEEP_HOURS, then the first of each day for KEEP_DAYS
	now=$(date +%s)
	previous=
	for folder in $(ls /backups | grep -E '^[0-9]{8}T[0-9]{6}Z$' | sort); do
		day=$(echo "$folder" | cut -c1-8)
		at=$(date -u -d "$(echo "$folder" | sed -E 's/^(....)(..)(..)T(..)(..)(..)Z$/\1-\2-\3 \4:\5:\6/')" +%s)
		age=$((now - at))
		if [ "$age" -gt $((AIS_BACKUP_KEEP_DAYS * 86400)) ] ||
			{ [ "$age" -gt $((AIS_BACKUP_KEEP_HOURS * 3600)) ] && [ "$day" = "$previous" ]; }; then
			rm -f "/backups/$folder/db.dump.age" "/backups/$folder/manifest.txt"
			rmdir "/backups/$folder"
		else
			previous=$day
		fi
	done
}

case "${1:-loop}" in
once)
	start=$(date +%s)
	once
	metrics 1 $(($(date +%s) - start)) "$bytes"
	echo "backup $name ok, restored and counted, $bytes bytes"
	;;
prune) prune ;;
loop)
	trap 'stop_check; exit 0' TERM INT
	while :; do
		start=$(date +%s)
		# A separate process: a failure is reported, the loop goes on. Old copies go only after a good one.
		if sh "$0" once; then
			sh "$0" prune || echo "prune failed" >&2
			pause=$AIS_BACKUP_EVERY_SECONDS
		else
			echo "backup FAILED" >&2
			metrics 0 $(($(date +%s) - start)) 0
			pause=300
			[ "$AIS_BACKUP_EVERY_SECONDS" -lt 300 ] && pause=$AIS_BACKUP_EVERY_SECONDS
		fi
		sleep "$pause" &
		wait $!
	done
	;;
*) echo "loop|once|prune" >&2 && exit 2 ;;
esac
