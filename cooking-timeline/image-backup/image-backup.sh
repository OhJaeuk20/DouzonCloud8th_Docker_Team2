#!/usr/bin/env bash
# Harbor 이미지 백업 - worker1(192.168.0.221)에서 실행
# 하는 일 : images.txt 에 적힌 Harbor 이미지를 tar 파일로 저장 (Harbor 서버가 고장 나도 이 파일로 되살림)
# 저장 위치: ~/Project/backup/images/이름_태그.tar
# 쓰는 법 : image-backup.sh            백업 (이미 저장한 태그는 건너뜀)
#           image-backup.sh check      저장된 파일이 깨지지 않았는지 검사
#           되살리기: docker load -i 파일.tar
set -euo pipefail

HARBOR="192.168.0.224"
BASE="$HOME/Project/backup"
OUT="$BASE/images"
LIST="$BASE/images.txt"          # 한 줄에 하나: app/cooking-web:1.2
LOG="$OUT/backup.log"
MIN_FREE_GB=10                   # 디스크가 이보다 적게 남으면 멈춤

umask 077                        # 백업 파일은 주인만 읽기
mkdir -p "$OUT"
cd "$OUT"
log() { echo "$(date '+%F %T') $*" | tee -a "$LOG"; }

if [ "${1:-}" = "check" ]; then
  cat ./*.sha256 | sha256sum -c --quiet && log "OK check $(ls ./*.tar | wc -l) files"
  exit
fi

saved=0; skipped=0; failed=0
# images.txt + 지금 이 서버에서 떠 있는 Harbor 이미지 (새 버전을 목록에 안 적어도 잡힘)
while read -r name; do
  img="$HARBOR/$name"
  file="$(echo "$name" | tr '/:' '__').tar"
  # 우리 팀은 태그를 덮어쓰지 않으므로, 같은 태그는 한 번만 저장하면 됨
  if [ -f "$file" ] && [ -f "$file.sha256" ]; then skipped=$((skipped + 1)); continue; fi
  if [ "$(df -BG --output=avail "$OUT" | tail -1 | tr -dc 0-9)" -lt "$MIN_FREE_GB" ]; then
    log "FAIL 디스크가 ${MIN_FREE_GB}GB 미만이라 멈춤"; exit 1
  fi
  # 원래 이 서버에 있던 이미지인지 기억 (없던 것만 나중에 지움)
  had=yes; docker image inspect "$img" >/dev/null 2>&1 || had=no
  if { [ "$had" = yes ] || docker pull -q --platform linux/amd64 "$img" >/dev/null; } \
     && docker save --platform linux/amd64 -o "$file.tmp" "$img" \
     && tar -tf "$file.tmp" >/dev/null; then
    mv "$file.tmp" "$file"       # 끝까지 저장된 것만 진짜 이름을 줌
    sha256sum "$file" > "$file.sha256"
    saved=$((saved + 1))
    log "OK $name $(du -h "$file" | cut -f1)"
  else
    rm -f "$file.tmp"
    failed=$((failed + 1))
    log "FAIL $name"
  fi
  if [ "$had" = no ]; then docker image rm "$img" >/dev/null 2>&1 || true; fi
done < <( { grep -vE '^[[:space:]]*(#|$)' "$LIST"; docker ps --format '{{.Image}}' | sed -n "s|^$HARBOR/||p"; } | sort -u )

log "DONE 저장 $saved, 건너뜀 $skipped, 실패 $failed, 전체 $(du -sh "$OUT" | cut -f1)"
[ "$failed" -eq 0 ]
