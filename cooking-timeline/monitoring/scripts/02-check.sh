#!/bin/bash
# worker3에서 실행: 메트릭과 로그가 서버별로 들어오는지 확인한다
q() { curl -s -G localhost:9090/api/v1/query --data-urlencode "query=$1" | python3 -c '
import sys,json
for r in json.load(sys.stdin)["data"]["result"]:
    print("  ", {k:v for k,v in r["metric"].items()}, r["value"][1])'; }
echo "[node 메트릭 수]";      q 'count by (instance) ({job="node"})'
echo "[cadvisor 메트릭 수]";  q 'count by (instance) ({job="cadvisor"})'
echo "[컨테이너 수]";         q 'count by (instance) (container_last_seen{name!=""})'
echo "[컨테이너 이름 예]";    q 'count by (instance,name) (container_last_seen{name!=""})' | head -8
echo "[파일시스템]";          q 'node_filesystem_size_bytes{instance="worker3"}' | cut -c1-200
echo "[로그 줄 수, 최근 10분]"
curl -s -G localhost:3100/loki/api/v1/query --data-urlencode 'query=sum by (host,job) (count_over_time({job=~".+"}[10m]))' | python3 -c '
import sys,json
for r in sorted(json.load(sys.stdin)["data"]["result"], key=lambda r: str(r["metric"])):
    print("  ", r["metric"], r["value"][1])'
echo "[명령 기록 로그, 최근 1시간]"
curl -s -G localhost:3100/loki/api/v1/query --data-urlencode 'query=sum by (host) (count_over_time({syslog_identifier="cmdlog"}[1h]))' | python3 -c '
import sys,json
for r in sorted(json.load(sys.stdin)["data"]["result"], key=lambda r: str(r["metric"])):
    print("  ", r["metric"], r["value"][1])'
