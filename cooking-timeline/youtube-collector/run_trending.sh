#!/bin/sh
# 인기 레시피 영상 하루 1번 수집 (cron용). 키는 ~/.secrets/youtube.env에서 읽는다.
cd "$(dirname "$0")" || exit 1
set -a; . "$HOME/.secrets/youtube.env"; set +a
mkdir -p data
echo "== $(date '+%F %T')" >> data/trending.log
python3 collect.py trending >> data/trending.log 2>&1
