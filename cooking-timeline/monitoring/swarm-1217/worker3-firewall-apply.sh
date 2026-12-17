#!/bin/bash
# 요리조리 worker3 모니터링 포트 접근 제한 (2026-12-17, 보안 점검 지적 대응)
# 위치: /home/kevin/project/monitoring/server/firewall/apply.sh
#
# 왜 필요한가: docker 가 게시한 포트는 ufw 를 거치지 않고 열린다(ufw 는 22 만 허용인데도 9090 등이 LAN 전체에 열려 있었다).
#   docker 가 비워 두는 DOCKER-USER 체인에 규칙을 넣어야 막힌다.
#
# 막는 내용 (밖에서 enp0s3 로 들어오는 것만. worker3 안에서 쓰는 것과 컨테이너끼리(mon_net)는 그대로):
#   Prometheus 9090, Loki 3100  -> 팀 서버 192.168.0.220~228 만 허용 (9대의 Alloy 가 수치·로그를 보내는 길)
#   Tempo 4317                  -> worker2(192.168.0.222) 만 허용 (worker2 Alloy 가 추적을 보내는 길)
#   Alertmanager 9093, Tempo 3200 -> 밖에서는 전부 차단 (Prometheus·Grafana 는 mon_net 안에서 이름으로 쓴다)
#   Grafana 3000, Kibana 5601 은 건드리지 않는다(사람이 보는 화면).
#
# 사용:  sudo bash apply.sh          규칙 적용 + 재부팅 후에도 다시 적용되게 등록
#        sudo bash apply.sh remove   전부 되돌리기
#        sudo bash apply.sh status   지금 규칙 보기
set -euo pipefail
IF=enp0s3
CH=YORIJORI-MON
TEAM=192.168.0.220-192.168.0.228
OTLP_FROM=192.168.0.222
BIN=/usr/local/sbin/yorijori-mon-firewall
UNIT=/etc/systemd/system/yorijori-mon-firewall.service

rules() {
  iptables -N "$CH" 2>/dev/null || iptables -F "$CH"
  for p in 9090 3100; do
    iptables -A "$CH" -p tcp -m conntrack --ctorigdstport "$p" --ctdir ORIGINAL -m iprange ! --src-range "$TEAM" -j DROP
  done
  iptables -A "$CH" -p tcp -m conntrack --ctorigdstport 4317 --ctdir ORIGINAL ! -s "$OTLP_FROM" -j DROP
  for p in 9093 3200; do
    iptables -A "$CH" -p tcp -m conntrack --ctorigdstport "$p" --ctdir ORIGINAL -j DROP
  done
  iptables -A "$CH" -j RETURN
  iptables -C DOCKER-USER -i "$IF" -j "$CH" 2>/dev/null || iptables -I DOCKER-USER 1 -i "$IF" -j "$CH"
}

unrules() {
  while iptables -D DOCKER-USER -i "$IF" -j "$CH" 2>/dev/null; do :; done
  iptables -F "$CH" 2>/dev/null || true
  iptables -X "$CH" 2>/dev/null || true
}

status() {
  echo "--- DOCKER-USER"; iptables -S DOCKER-USER
  echo "--- $CH"; iptables -S "$CH" 2>/dev/null || echo "(없음)"
}

case "${1:-install}" in
  rules)  rules ;;
  status) status ;;
  remove)
    unrules
    systemctl disable --now yorijori-mon-firewall.service 2>/dev/null || true
    rm -f "$UNIT" "$BIN"
    systemctl daemon-reload
    echo "되돌림 완료"; status ;;
  install)
    [ "$(id -u)" = 0 ] || { echo "sudo 로 실행해야 합니다"; exit 1; }
    iptables -S DOCKER-USER > /dev/null     # 체인이 없으면 여기서 멈춘다(아무것도 안 바뀜)
    install -m 755 -o root -g root "$0" "$BIN"
    cat > "$UNIT" <<EOF
[Unit]
Description=Yorijori worker3 monitoring port restriction (DOCKER-USER)
After=docker.service
PartOf=docker.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=$BIN rules
ExecStop=/bin/true

[Install]
WantedBy=docker.service
EOF
    systemctl daemon-reload
    systemctl enable yorijori-mon-firewall.service > /dev/null 2>&1
    rules
    systemctl start yorijori-mon-firewall.service
    echo "적용 완료"; status ;;
  *) echo "사용: $0 [install|remove|status|rules]"; exit 1 ;;
esac
