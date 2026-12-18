#!/usr/bin/env bash
# 몽고 대표(PRIMARY) 강제 종료 시험 + RPO 시험 + ES 반영 시험 (12/17, 김진형 요청)
# 어디서: worker4 에서 kevin 으로 실행. 관리자 계정 이름·비번은 실행할 때 물어봄 (화면·파일에 안 남음)
# 순서: ① 대표를 worker4 의 mongo1 로 옮김 → ② 시험 문서 1건 저장 → ③ mongo1 을 docker kill
#       → ④ 새 대표가 뽑힐 때까지 시간 → ⑤ 시험 문서가 남았는지 → ⑥ recipes 에 시험 레시피 넣었다 지움(ES 반영은 Claude 가 worker6 에서 잼)
set -u
T(){ date '+%H:%M:%S.%3N'; }
read -rp "몽고 관리자 계정 이름: " MU
read -rsp "비밀번호 (화면에 안 보임): " MP; echo
# 결과를 파일에도 남김 (비번은 안 찍힘)
exec > >(tee -a ~/Project/backup/rto-test.log) 2>&1
IMG=$(docker inspect -f '{{.Config.Image}}' "$(docker ps -q --filter name=yorijori_mongo1)")
H="mongo1:27017,mongo2:27017,mongo3:27017"
# 시험용 임시 컨테이너 (db_net 에 붙어 이름으로 몽고를 부름. 끝나면 지움)
docker run -d --rm --name mongo-rto-test --network db_net --memory 256m --entrypoint sleep "$IMG" 900 >/dev/null || exit 1
trap 'docker rm -f mongo-rto-test >/dev/null 2>&1' EXIT
# js 실행: 첫 인자 = 접속 주소 뒷부분, 둘째 = 실행할 js
q(){ docker exec -e MU="$MU" -e MP="$MP" mongo-rto-test sh -c "mongosh --quiet --host '$1' -u \"\$MU\" -p \"\$MP\" --authenticationDatabase admin --eval '$2'" 2>&1 | tail -1; }
qd(){ q "$1" "$2"; }   # 한 대에 직접 붙음 (예: mongo3:27017/?directConnection=true 대신 --host mongo3:27017)
role(){ docker exec mongo-rto-test mongosh --quiet --host "$1" --eval 'const h=db.hello(); print(h.isWritablePrimary?"PRIMARY":(h.secondary?"SECONDARY":"OTHER"))' 2>/dev/null | tail -1; }

echo "[$(T)] 시작 전 대표: $(q "rs-yorijori/$H" 'print(db.hello().primary)')"
echo "[$(T)] 우선순위: $(q "rs-yorijori/$H" 'print(rs.conf().members.map(m=>m.host+"="+m.priority).join(" "))')"
echo "[$(T)] recipes 건수: $(q "rs-yorijori/$H" 'print(db.getSiblingDB("yorijori").recipes.countDocuments({}))')"
if [ "$(q "rs-yorijori/$H" 'print(1)')" != "1" ]; then echo "로그인 실패. 계정 이름·비번을 확인해 줘. 아무것도 안 바꿨어."; exit 1; fi

# ① mongo3 를 120초 동안 대표 후보에서 빼고, 지금 대표를 내려놓게 함 → mongo1 이 대표가 됨
echo "[$(T)] mongo3 잠깐 후보 제외: $(qd mongo3:27017 'print(JSON.stringify(rs.freeze(120).ok))')"
echo "[$(T)] 지금 대표 내려놓기(60초): $(q "rs-yorijori/$H" 'try{print(db.adminCommand({replSetStepDown:60,secondaryCatchUpPeriodSecs:15}).ok)}catch(e){print("ok(연결 끊김은 정상)")}')"
for i in $(seq 1 120); do [ "$(role mongo1:27017)" = PRIMARY ] && break; sleep 0.5; done
echo "[$(T)] mongo1 상태: $(role mongo1:27017)"
if [ "$(role mongo1:27017)" != PRIMARY ]; then echo "mongo1 이 대표가 안 됨. 여기서 멈춤 (60초 뒤 원래대로 돌아감)"; qd mongo3:27017 'rs.freeze(0); print(1)' >/dev/null; exit 1; fi
qd mongo3:27017 'print(rs.freeze(0).ok)' >/dev/null; echo "[$(T)] mongo3 후보 복귀"

# ② 시험 문서 1건 저장 (과반수 저장 확인까지 기다림)
echo "[$(T)] 시험 문서 저장: $(q "rs-yorijori/$H" 'const r=db.getSiblingDB("yorijori").rto_test.insertOne({_id:"before-kill",at:new Date()},{writeConcern:{w:"majority"}}); print(r.acknowledged)')"

# ③ 대표 mongo1 강제 종료
OLD=$(docker ps -q --filter name=yorijori_mongo1); K=$(date +%s.%N)
docker kill "$OLD" >/dev/null; echo "[$(T)] mongo1(대표) docker kill"

# ④ 새 대표가 뽑힐 때까지
NEW=""; for i in $(seq 1 600); do
  for m in mongo3 mongo2; do [ "$(role $m:27017)" = PRIMARY ] && NEW=$m && break 2; done; sleep 0.2; done
echo "[$(T)] 새 대표 $NEW, 걸린 시간 $(echo "$(date +%s.%N) - $K" | bc | cut -c1-5)초"

# ⑤ 시험 문서가 남았는지
echo "[$(T)] 시험 문서 남음?: $(q "rs-yorijori/$H" 'print(db.getSiblingDB("yorijori").rto_test.findOne({_id:"before-kill"},null,{readConcern:{level:"majority"}})?"있음":"없음")')"
q "rs-yorijori/$H" 'db.getSiblingDB("yorijori").rto_test.drop(); print(1)' >/dev/null; echo "[$(T)] 시험 컬렉션 지움"

# ⑥ ES 반영 시험: recipes 에 시험 레시피 1건 → 60초 → 지움 → 60초
echo "[$(T)] ES 시험 레시피 넣음: $(q "rs-yorijori/$H" 'print(db.getSiblingDB("yorijori").recipes.insertOne({_id:ObjectId("5150f0f0f0f0f0f0f0f0f0f0"),title:"RTO시험문서 곧 지움"},{writeConcern:{w:"majority"}}).acknowledged)')"
sleep 60
echo "[$(T)] ES 시험 레시피 지움: $(q "rs-yorijori/$H" 'print(db.getSiblingDB("yorijori").recipes.deleteOne({_id:ObjectId("5150f0f0f0f0f0f0f0f0f0f0")},{writeConcern:{w:"majority"}}).deletedCount)')"
sleep 60

# 마무리 확인
for i in $(seq 1 60); do [ "$(role mongo1:27017)" = SECONDARY ] && break; sleep 2; done
echo "[$(T)] 끝 상태: mongo1=$(role mongo1:27017) mongo2=$(role mongo2:27017) mongo3=$(role mongo3:27017)"
echo "[$(T)] recipes 건수: $(q "rs-yorijori/$H" 'print(db.getSiblingDB("yorijori").recipes.countDocuments({}))')"
echo "끝. 이 화면을 그대로 캡처하거나 '끝났어'라고 알려 줘."
