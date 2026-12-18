#!/usr/bin/env bash
# 대표(PRIMARY)를 팀 계획대로 worker5 의 mongo2 로 되돌림 (12/17 시험 뒤 정리). worker4 에서 실행
set -u
T(){ date '+%H:%M:%S'; }
read -rp "몽고 관리자 계정 이름: " MU
read -rsp "비밀번호 (화면에 안 보임): " MP; echo
IMG=$(docker inspect -f '{{.Config.Image}}' "$(docker ps -q --filter name=yorijori_mongo1)")
H="rs-yorijori/mongo1:27017,mongo2:27017,mongo3:27017"
docker run -d --rm --name mongo-primary-back --network db_net --memory 256m --entrypoint sleep "$IMG" 300 >/dev/null || exit 1
trap 'docker rm -f mongo-primary-back >/dev/null 2>&1' EXIT
q(){ docker exec -e MU="$MU" -e MP="$MP" mongo-primary-back sh -c "mongosh --quiet --host '$1' -u \"\$MU\" -p \"\$MP\" --authenticationDatabase admin --eval '$2'" 2>&1 | tail -1; }
role(){ docker exec mongo-primary-back mongosh --quiet --host "$1" --eval 'const h=db.hello(); print(h.isWritablePrimary?"PRIMARY":(h.secondary?"SECONDARY":"OTHER"))' 2>/dev/null | tail -1; }
[ "$(q "$H" 'print(1)')" = "1" ] || { echo "로그인 실패. 아무것도 안 바꿨어."; exit 1; }
echo "[$(T)] 지금 대표: $(q "$H" 'print(db.hello().primary)')"
[ "$(role mongo2:27017)" = PRIMARY ] && { echo "이미 mongo2 가 대표야. 할 일 없음."; exit 0; }
# mongo1 을 60초 동안 후보에서 빼고 지금 대표를 내려놓게 함 → mongo2 가 대표가 됨
q mongo1:27017 'print(rs.freeze(60).ok)' >/dev/null
q "$H" 'try{db.adminCommand({replSetStepDown:60,secondaryCatchUpPeriodSecs:15})}catch(e){}; print(1)' >/dev/null
for i in $(seq 1 120); do [ "$(role mongo2:27017)" = PRIMARY ] && break; sleep 0.5; done
q mongo1:27017 'print(rs.freeze(0).ok)' >/dev/null
echo "[$(T)] 끝 상태: mongo1=$(role mongo1:27017) mongo2=$(role mongo2:27017) mongo3=$(role mongo3:27017)"
echo "끝. '끝났어'라고 알려 줘."