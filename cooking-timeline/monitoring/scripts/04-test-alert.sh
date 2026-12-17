#!/bin/bash
# worker3에서 실행: Alertmanager에 테스트 알림 1건을 넣어 Slack까지 가는지 확인한다
NOW=$(date -u +%Y-%m-%dT%H:%M:%SZ)
END=$(date -u -d '+3 minutes' +%Y-%m-%dT%H:%M:%SZ)
curl -s -X POST localhost:9093/api/v2/alerts -H 'Content-Type: application/json' -d "[{
  \"labels\": {\"alertname\": \"테스트알림\", \"instance\": \"worker3\", \"severity\": \"info\"},
  \"annotations\": {\"summary\": \"요리조리 모니터링 Slack 알림 테스트입니다\", \"description\": \"이 메시지가 보이면 알림 연결이 정상입니다. 3분 뒤 자동으로 해결 알림이 옵니다.\"},
  \"startsAt\": \"$NOW\", \"endsAt\": \"$END\"
}]"
echo "sent, waiting 45s for group_wait..."
sleep 45
curl -s localhost:9093/metrics | grep -E '^alertmanager_notifications(_failed)?_total\{integration="slack"'
docker logs alertmanager 2>&1 | grep -iE 'level=(error|warn)' | tail -3 | cut -c1-300
