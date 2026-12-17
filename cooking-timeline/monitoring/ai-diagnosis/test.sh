#!/bin/bash
# AI 진단 테스트 도구 (worker3에서 실행)
#   ./test.sh context 메모리높음 worker1        Claude를 부르지 않고 보낼 자료만 확인 (무료)
#   ./test.sh alert   메모리높음 worker1        .env의 모델 1개로 진단, 결과는 화면에만
#   ./test.sh compare 메모리높음 worker1        Sonnet과 Opus에 같은 자료를 보내 비교, 화면에만
#   ./test.sh compare 컨테이너재시작반복 worker2 nginx
#   ./test.sh table                              지금까지의 시간·토큰·비용 표
# 끝에 slack 을 붙이면 Slack 채널에도 올린다. 예: ./test.sh compare 메모리높음 worker1 "" slack
MODE=${1:-context}; NAME=${2:-메모리높음}; INST=${3:-worker3}; CNAME=${4:-}; SLACK=${5:-}
URL=http://127.0.0.1:8085
if [ "$MODE" = "table" ]; then
  python3 - <<'EOF'
import json, os
p = os.path.expanduser("~/project/ai-diagnosis/data/usage.jsonl")
print(f"{'시각':19} {'모드':7} {'모델':18} {'알림':12} {'서버':9} {'초':>5} {'입력':>6} {'출력':>6} {'달러':>8}")
tot = {}
for l in open(p, encoding="utf-8"):
    r = json.loads(l)
    print(f"{r['time']:19} {r['mode']:7} {r['model']:18} {r['alertname']:12} {r['instance']:9} "
          f"{r['seconds']:5} {r['input_tokens']:6} {r['output_tokens']:6} {r['cost_usd']:8.4f}")
    t = tot.setdefault(r['model'], [0, 0, 0.0]); t[0] += 1; t[1] += r['seconds']; t[2] += r['cost_usd']
print()
for m, (n, s, c) in tot.items():
    print(f"{m}: {n}회, 평균 {s/n:.1f}초, 평균 ${c/n:.4f}, 합계 ${c:.4f}")
EOF
  exit
fi
Q="slack=0"; [ "$SLACK" = "slack" ] && Q="slack=1"
LABELS="\"alertname\":\"$NAME\",\"instance\":\"$INST\",\"severity\":\"warning\""
[ -n "$CNAME" ] && LABELS="$LABELS,\"name\":\"$CNAME\""
ALERT="{\"status\":\"firing\",\"labels\":{$LABELS},\"annotations\":{\"summary\":\"$INST $NAME (테스트)\",\"description\":\"테스트로 보낸 알림입니다.\"},\"startsAt\":\"$(date -Iseconds)\",\"fingerprint\":\"test-$(date +%s)\"}"
case $MODE in
  context) curl -s -X POST "$URL/context" -d "$ALERT" | python3 -c 'import sys,json; d=json.load(sys.stdin); print(d["context"]); print("\n글자 수:", d["chars"])' ;;
  alert)   curl -s -X POST "$URL/alert?wait=1&$Q" -d "{\"alerts\":[$ALERT]}" | python3 -c 'import sys,json; [print(x["message"]) for x in json.load(sys.stdin)]' ;;
  compare) curl -s -X POST "$URL/compare?$Q" -d "$ALERT" | python3 -c 'import sys,json; print(json.load(sys.stdin)["message"])' ;;
esac
