#!/bin/bash
# Demo: start a test container on worker3 that keeps dying (restart loop).
# Touches nothing else. Usage: start.sh [name]
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
N=$(cat "$DIR/.count" 2>/dev/null || echo 0)
N=$((N+1))
NAME="${1:-demo-crashloop-$N}"
if docker ps -a --format '{{.Names}}' | grep -qx "$NAME"; then
  echo "already exists: $NAME"; exit 1
fi
docker run -d --name "$NAME" --label yorijori-demo=crashloop --restart always \
  --memory 32m --cpus 0.2 --log-opt max-size=1m \
  busybox:latest sh -c 'echo "demo app starting"; sleep 20; echo "FATAL: cannot connect to database (demo)"; exit 1' >/dev/null
echo "$N" > "$DIR/.count"
echo "$NAME $(date '+%F %T')" | tee -a "$DIR/history.log"
