#!/bin/bash
# worker3에서 모니터링 이미지를 받고 버전을 확인한다
docker compose version
for i in prom/prometheus:latest grafana/loki:latest grafana/grafana:latest grafana/alloy:latest; do
  docker pull -q "$i"
done
docker run --rm prom/prometheus:latest --version 2>&1 | head -1
docker run --rm grafana/loki:latest -version 2>&1 | head -1
docker run --rm --entrypoint grafana grafana/grafana:latest --version 2>&1 | head -1
docker run --rm grafana/alloy:latest --version 2>&1 | head -1
timedatectl | grep -i zone
df -h /var/lib/docker | tail -1
