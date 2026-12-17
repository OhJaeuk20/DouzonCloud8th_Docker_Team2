#!/bin/bash
# 각 서버에서 실행: root 계정의 /root/.bashrc 끝에도 같은 명령 기록 설정을 한 번만 덧붙인다
# sudo 대신, root 권한으로 도는 임시 컨테이너에 /root 폴더를 붙여서 파일을 고친다
docker run --rm --entrypoint sh \
  -v /root:/hostroot \
  -v /home/kevin/project/monitoring/agent/bashrc-cmdlog.sh:/snip:ro \
  grafana/alloy:v1.22.0 -c '
    f=/hostroot/.bashrc
    touch "$f"
    if grep -q ">>> yorijori-monitoring >>>" "$f"; then
      echo "already installed"
    else
      cp -p "$f" /hostroot/.bashrc.bak-before-monitoring
      cat /snip >> "$f"
      echo "installed"
    fi
    grep -c "yorijori-monitoring" "$f"
    ls -l "$f" /hostroot/.bashrc.bak-before-monitoring
  '
