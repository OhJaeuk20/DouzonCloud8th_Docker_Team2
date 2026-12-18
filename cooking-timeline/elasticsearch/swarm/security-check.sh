#!/usr/bin/env bash
# 이 서버에서 켜져 있는 컨테이너의 보안 설정을 표로 보여 줌. 읽기만 하고 아무것도 바꾸지 않음
# 쓰는 법: ./security-check.sh            (이 서버의 모든 컨테이너)
#          ./security-check.sh yorijori   (이름에 yorijori 가 들어간 것만)
# 비밀번호 값은 찍지 않고, 비밀번호처럼 보이는 환경변수의 "이름"만 보여 줌
set -uo pipefail

echo "서버: $(hostname)  Docker $(docker info --format '{{.ServerVersion}}')  스웜: $(docker info --format '{{.Swarm.LocalNodeState}}')"
printf '%-34s %-6s %-9s %-10s %-9s %-8s %s\n' CONTAINER UID CAPEFF NONEWPRIV PRIVILEGED MEMORY PASSWORD_ENV
bad=0
for c in $(docker ps -q --filter "name=${1:-}"); do
  name=$(docker inspect -f '{{.Name}}' "$c" | cut -c2-34)
  pid=$(docker inspect -f '{{.State.Pid}}' "$c")
  # /proc/<번호>/status = 설정 파일이 아니라 리눅스가 지금 실제로 적용하고 있는 값
  uid=$(awk '/^Uid:/{print $3}' "/proc/$pid/status")                 # 0 이면 root
  cap=$(awk '/^CapEff:/{print $2}' "/proc/$pid/status")              # 0 이면 특수 권한이 하나도 없음
  nnp=$(awk '/^NoNewPrivs:/{print $2}' "/proc/$pid/status")          # 1 이면 실행 중에 권한을 올릴 수 없음. 스웜은 이 설정을 지원하지 않아 0 이 정상 → 보여 주기만 하고 CHECK 에는 안 넣음
  priv=$(docker inspect -f '{{.HostConfig.Privileged}}' "$c")        # true 면 서버를 통째로 만질 수 있음
  mem=$(docker inspect -f '{{.HostConfig.Memory}}' "$c"); [ "$mem" = 0 ] && mem=none || mem="$((mem / 1048576))M"
  # docker inspect 로 누구나 볼 수 있는 환경변수에 비밀번호가 있는지 (이름만). _FILE 로 끝나면 파일 위치라서 괜찮음
  env=$(docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$c" | grep -iE '^[^=]*(PASS|SECRET|TOKEN|API_?KEY|URI|DSN)[^=]*=.+' | cut -d= -f1 | grep -viE '_FILE$' | paste -sd, -)
  [ "$((16#$cap))" = 0 ] && cap=0 || cap=YES
  mark=OK; { [ "$uid" = 0 ] || [ "$cap" != 0 ] || [ "$priv" = true ] || [ "$mem" = none ] || [ -n "$env" ]; } && { mark=CHECK; bad=$((bad + 1)); }
  printf '%-34s %-6s %-9s %-10s %-9s %-8s %s  [%s]\n' "$name" "$uid" "$cap" "$nnp" "$priv" "$mem" "${env:--}" "$mark"
done
echo "확인이 필요한 컨테이너: ${bad}개  (좋은 값: UID 0 아님, CAPEFF 0, PRIVILEGED false, MEMORY 있음, PASSWORD_ENV - / NONEWPRIV 는 참고용: 스웜에서는 0)"