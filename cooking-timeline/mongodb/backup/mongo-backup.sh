#!/usr/bin/env bash
# yorijori MongoDB backup - runs on worker4 (192.168.0.226)
# What : dump DB "yorijori" with the read-only account into one gzip archive file
# Where: ~/Project/backup/mongo/yorijori_YYYYmmdd_HHMMSS.archive.gz
# Note : read-only. It never writes to the running DB and never touches volumes.
set -euo pipefail

BACKUP_DIR="$HOME/Project/backup/mongo"            # where archive files are kept on worker4
ENV_FILE="$HOME/Project/backup/.mongo-backup.env"  # chmod 600, one line: MONGO_BACKUP_PASSWORD=...
IMAGE="mongo:8.0.38"                               # same version as the servers (has mongodump 100.20.1)
NETWORK="db_net"                                   # swarm overlay network (attachable) -> reach mongo1~3 by service name
RS="rs-yorijori/mongo1:27017,mongo2:27017,mongo3:27017"  # replica set name / members
DB="yorijori"                                      # database to dump
DB_USER="yorijori_reader"                          # read-only account
AUTH_DB="admin"                                    # account lives in admin (checked 2026-12-14)
KEEP_DAYS=7                                        # archives older than this are deleted
LOG="$BACKUP_DIR/backup.log"                       # one line per run

mkdir -p "$BACKUP_DIR"
STAMP="$(date +%Y%m%d_%H%M%S)"
OUT="$BACKUP_DIR/${DB}_${STAMP}.archive.gz"

# mongodump runs in its own throw-away container with its own 256m limit,
# NOT inside mongo1~3 (they are close to their 512m limit; an extra process there could get mongod killed).
# The password comes from the env file into a config file inside that container,
# so it is not visible in "ps" or shell history. --rm removes the container (and the config) afterwards.
docker run --rm --network "$NETWORK" --memory 256m --env-file "$ENV_FILE" "$IMAGE" sh -c '
  umask 077
  printf "password: \"%s\"\n" "$MONGO_BACKUP_PASSWORD" > /tmp/md.yaml
  exec mongodump --config /tmp/md.yaml \
    --host "'"$RS"'" --username "'"$DB_USER"'" --authenticationDatabase "'"$AUTH_DB"'" \
    --readPreference secondaryPreferred \
    --db "'"$DB"'" --gzip --archive
' > "$OUT.tmp" 2> "$OUT.log"

# Keep the file only if gzip can read it to the end (a cut-off dump is not a backup).
gzip -t "$OUT.tmp"
mv "$OUT.tmp" "$OUT"
chmod 600 "$OUT"

# Delete archives (and their logs) older than KEEP_DAYS so the disk does not fill up.
find "$BACKUP_DIR" -name "${DB}_*.archive.gz*" -mtime +"$KEEP_DAYS" -delete

# mongodump prints "done dumping yorijori.recipes (N documents)" -> keep the counts in the log line.
COUNTS="$(grep -o 'done dumping [^ ]* ([0-9]* documents)' "$OUT.log" | sed 's/done dumping //' | tr '\n' ' ')"
echo "$(date '+%F %T') OK $(du -h "$OUT" | cut -f1) $OUT $COUNTS" | tee -a "$LOG"
