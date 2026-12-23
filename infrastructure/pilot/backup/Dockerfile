# The database's own tools, so versions always match, and age to encrypt what leaves the machine.
FROM postgres:17-alpine@sha256:84962f84a57fd2e6333de040999ad81cb6497e10bbf428579955fec06c5db325
RUN apk upgrade --no-cache && apk add --no-cache age && rm /usr/local/bin/gosu \
 && mkdir -p /scratch /metrics /backups && chown postgres:postgres /scratch /metrics /backups
COPY backup.sh /usr/local/bin/ais-backup
USER postgres
ENTRYPOINT ["sh", "/usr/local/bin/ais-backup"]
CMD ["loop"]
