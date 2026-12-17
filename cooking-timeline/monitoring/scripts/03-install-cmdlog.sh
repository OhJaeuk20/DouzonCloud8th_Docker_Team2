#!/bin/bash
# 각 서버에서 실행: ~/.bashrc 끝에 명령 기록 설정을 한 번만 덧붙인다 (원본은 백업)
set -e
SNIP=~/project/monitoring/agent/bashrc-cmdlog.sh
if grep -q '>>> yorijori-monitoring >>>' ~/.bashrc; then
  echo "already installed"
else
  cp -p ~/.bashrc ~/.bashrc.bak-before-monitoring
  cat "$SNIP" >> ~/.bashrc
  echo "installed"
fi
# 문법 검사와 동작 시험 (대화형 셸을 흉내 내서 명령 하나를 기록해 본다)
bash -n ~/.bashrc && echo "syntax ok"
