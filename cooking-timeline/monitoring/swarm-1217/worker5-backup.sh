#!/bin/bash
# 요리조리 DB 백업 (worker5 에서 실행): mariadb2 에서 전체 덤프 -> 압축 -> harbor+manager(192.168.0.224)로 scp -> 양쪽에서 7일 지난 파일 삭제
# 위치: /home/kevin/project/mariadb/backup.sh     cron(kevin):  0 3 * * * /home/kevin/project/mariadb/backup.sh
# 준비: worker5 의 kevin 이 192.168.0.224 로 비밀번호 없이 ssh 되도록 키 등록(ssh-keygen, ssh-copy-id).
# 비밀번호는 컨테이너 안에서 읽는다(보안상 생략). 2026-12-17 stack 전환: 컨테이너 이름이 db_mariadb2.1.xxx 로 바뀌고 비밀번호가 secret 파일(/run/secrets/db_backup_pw)로 바뀌어 두 줄 수정
# 2026-12-14 추가: 결과를 수치 파일(*.prom)로 남긴다 -> Alloy 가 읽어 Prometheus 로 보냄 -> 실패하면 Slack 알림
set -euo pipefail
DIR=/home/kevin/project/mariadb/backup
REMOTE=kevin@192.168.0.224
PROM=/home/kevin/project/monitoring/agent/textfile
DB=mariadb

# 수치 파일 쓰기. 반쯤 쓰인 파일을 Alloy 가 읽지 않도록 임시 파일에 쓰고 이름을 바꾼다
write_run() {   # $1 = 1(성공) 또는 0(실패)
  mkdir -p "$PROM"
  {
    echo "# HELP yorijori_backup_last_run_success Last backup run result (1 ok, 0 failed)"
    echo "# TYPE yorijori_backup_last_run_success gauge"
    echo "yorijori_backup_last_run_success{db=\"$DB\"} $1"
    echo "# HELP yorijori_backup_last_run_timestamp_seconds When the last backup run ended"
    echo "# TYPE yorijori_backup_last_run_timestamp_seconds gauge"
    echo "yorijori_backup_last_run_timestamp_seconds{db=\"$DB\"} $(date +%s)"
  } > "$PROM/.backup_${DB}_run.tmp"
  mv "$PROM/.backup_${DB}_run.tmp" "$PROM/backup_${DB}_run.prom"
}
write_success() {   # $1 = 백업 파일 경로
  {
    echo "# HELP yorijori_backup_last_success_timestamp_seconds When the last successful backup ended"
    echo "# TYPE yorijori_backup_last_success_timestamp_seconds gauge"
    echo "yorijori_backup_last_success_timestamp_seconds{db=\"$DB\"} $(date +%s)"
    echo "# HELP yorijori_backup_last_size_bytes Size of the last successful backup file"
    echo "# TYPE yorijori_backup_last_size_bytes gauge"
    echo "yorijori_backup_last_size_bytes{db=\"$DB\"} $(stat -c %s "$1")"
  } > "$PROM/.backup_${DB}_success.tmp"
  mv "$PROM/.backup_${DB}_success.tmp" "$PROM/backup_${DB}_success.prom"
}

trap 'logger -t yorijori-backup "백업 실패"; write_run 0' ERR
C="$(docker ps -q -f name='mariadb[0-9]' | head -1)"
[ -n "$C" ] || { echo "이 서버에 MariaDB 컨테이너가 없습니다"; false; }
F="yorijori_$(date +%Y%m%d_%H%M%S).sql.gz"
docker exec "$C" sh -c 'mariadb-dump -ubackup -p"${DB_BACKUP_PW:-$(cat /run/secrets/db_backup_pw)}" --single-transaction --routines --events --databases yorijori' | gzip > "$DIR/$F"
# 덤프가 끝까지 쓰였는지 확인: 압축이 온전하고, 마지막에 "Dump completed" 줄이 있어야 한다
gzip -t "$DIR/$F"
gunzip -c "$DIR/$F" | tail -3 | grep 'Dump completed' > /dev/null
ssh -o BatchMode=yes "$REMOTE" "mkdir -p $DIR"
scp -q -o BatchMode=yes "$DIR/$F" "$REMOTE:$DIR/"
find "$DIR" -name 'yorijori_*.sql.gz' -mtime +7 -delete
ssh -o BatchMode=yes "$REMOTE" "find $DIR -name 'yorijori_*.sql.gz' -mtime +7 -delete"
write_success "$DIR/$F"
write_run 1
logger -t yorijori-backup "백업 완료: $F ($(du -h "$DIR/$F" | cut -f1))"
# 복구:  gunzip -c 파일.sql.gz | docker exec -i <Master 컨테이너> sh -c 'mariadb -uroot -p"$MARIADB_ROOT_PASSWORD"'
