#!/bin/bash
# 각 서버에서 실행: ~/monitoring 을 ~/project/monitoring 으로 옮긴다
# compose 파일에 name: 이 고정돼 있어서 볼륨 이름(monitoring_*, monitoring-agent_*)은 그대로이고 데이터가 유지된다
set -e
OLD=~/monitoring
NEW=~/project/monitoring
if [ -d "$NEW" ]; then echo "already moved"; exit 0; fi
[ -d "$OLD" ] || { echo "no $OLD"; exit 1; }

# 1) 옛 위치에서 컨테이너를 내린다 (볼륨은 지우지 않는다)
[ -d "$OLD/server" ] && (cd "$OLD/server" && docker compose down)
(cd "$OLD/agent" && docker compose down)

# 2) 폴더를 옮긴다
mkdir -p ~/project
mv "$OLD" "$NEW"
sed -i 's#kevin/monitoring/#kevin/project/monitoring/#; s#~/monitoring/#~/project/monitoring/#' \
  "$NEW"/agent/docker-compose.yml "$NEW"/agent/*.sh
[ -f "$NEW/server/docker-compose.yml" ] && sed -i 's#kevin/monitoring/#kevin/project/monitoring/#' "$NEW/server/docker-compose.yml"

# 3) 새 위치에서 다시 올린다
[ -d "$NEW/server" ] && (cd "$NEW/server" && docker compose up -d)
(cd "$NEW/agent" && docker compose up -d)
sleep 5
docker ps --format '{{.Names}} {{.Status}}' | grep -E 'alloy|prometheus|loki|grafana|alertmanager'
ls -ld ~/project ~/project/monitoring
