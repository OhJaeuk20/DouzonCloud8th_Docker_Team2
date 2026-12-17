#!/bin/bash
# Demo cleanup: remove only the test containers made by start.sh (label yorijori-demo=crashloop).
IDS=$(docker ps -aq --filter label=yorijori-demo=crashloop)
if [ -z "$IDS" ]; then echo "nothing to remove"; exit 0; fi
docker ps -a --filter label=yorijori-demo=crashloop --format '{{.Names}} {{.Status}}'
docker rm -f $IDS >/dev/null
echo "removed $(date '+%F %T')"
