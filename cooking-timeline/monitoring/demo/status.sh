#!/bin/bash
# Demo status: test containers, firing alerts, recent AI diagnosis log lines.
date '+%F %T'
docker ps -a --filter label=yorijori-demo=crashloop --format '{{.Names}} | {{.Status}}'
echo "--- alerts (prometheus)"
P=$(docker ps -q --filter name=mon_prometheus | head -1)
docker exec "$P" wget -qO- 'http://localhost:9090/api/v1/alerts' 2>/dev/null | tr '{' '\n' | grep -E 'demo-crashloop|ai-test' | cut -c1-400
echo "--- alertmanager"
A=$(docker ps -q --filter name=mon_alertmanager | head -1)
docker exec "$A" wget -qO- 'http://localhost:9093/api/v2/alerts' 2>/dev/null | tr '{' '\n' | grep -E 'demo-crashloop' | cut -c1-300
echo "--- ai-diagnosis log"
D=$(docker ps -q --filter name=mon_ai-diagnosis | head -1)
docker logs --since 20m "$D" 2>&1 | tail -15
