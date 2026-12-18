#!/usr/bin/env bash
# 스웜으로 새로 띄운 ES 에 "역할 2개 + 계정 2개 + 색인 틀"을 넣는 스크립트 (한 번만 실행)
# 어디서: ES 컨테이너가 떠 있는 노드(worker6)에서 실행. 다른 노드에서는 docker exec 가 안 됨
# 사용: BACKEND_READER_PASSWORD='...' MONSTACHE_WRITER_PASSWORD='...' ./init-es-swarm.sh
#       (앞에 공백 한 칸을 두고 치면 bash 기록에 비밀번호가 안 남음)
# 레시피 문서는 이 스크립트가 넣지 않음 → Monstache 가 몽고에서 읽어 와서 채움

# 중간에 에러가 나면 바로 멈춤
set -euo pipefail
# 이 스크립트가 있는 폴더로 이동 (recipes-index.json 을 찾기 위해)
cd "$(dirname "$0")"

# 계정 2개의 비밀번호가 환경변수로 들어왔는지 확인 (없으면 여기서 멈춤)
: "${BACKEND_READER_PASSWORD:?BACKEND_READER_PASSWORD is required}"
: "${MONSTACHE_WRITER_PASSWORD:?MONSTACHE_WRITER_PASSWORD is required}"

# 스웜이 붙인 컨테이너 이름은 "스택이름_elasticsearch.1.ID" 라서 이름 일부로 찾음
CID="$(docker ps -q -f name=_elasticsearch. | head -1)"
[ -n "$CID" ] || { echo "이 노드에 elasticsearch 컨테이너가 없음 (docker service ps 로 어느 노드인지 확인)"; exit 1; }

# 컨테이너 안에서 curl 을 실행하는 함수. 관리자 비밀번호는 컨테이너 안 시크릿 파일에서 읽음(화면에 안 찍힘)
es() { docker exec -i "$CID" sh -c 'curl -s -u "elastic:$(cat /run/secrets/es_elastic_password)" -H "Content-Type: application/json" "$@"' sh "$@"; }

echo "[1/5] 역할 backend_reader : yorijori.* 색인을 읽기만"
es -X PUT http://localhost:9200/_security/role/backend_reader -d '{
  "cluster": ["monitor"],
  "indices": [{"names": ["yorijori.*"], "privileges": ["read", "view_index_metadata"]}]
}'; echo

echo "[2/5] 역할 monstache_writer : yorijori.* 색인에 쓰기·지우기 (다른 색인은 못 건드림)"
es -X PUT http://localhost:9200/_security/role/monstache_writer -d '{
  "cluster": ["monitor"],
  "indices": [{"names": ["yorijori.*"], "privileges": ["create_index", "index", "delete", "read", "view_index_metadata"]}]
}'; echo

echo "[3/5] 계정 backend_reader (백엔드가 검색할 때 쓰는 계정)"
es -X PUT http://localhost:9200/_security/user/backend_reader \
  -d "{\"password\": \"${BACKEND_READER_PASSWORD}\", \"roles\": [\"backend_reader\"]}"; echo

echo "[4/5] 계정 monstache_writer (Monstache 가 몽고 → ES 로 복사할 때 쓰는 계정)"
es -X PUT http://localhost:9200/_security/user/monstache_writer \
  -d "{\"password\": \"${MONSTACHE_WRITER_PASSWORD}\", \"roles\": [\"monstache_writer\"]}"; echo

echo "[5/5] 색인 yorijori.recipes (nori 분석기 + 칸 정의). 이미 있으면 건드리지 않음"
# 색인이 있는지 먼저 확인 (200 = 있음, 404 = 없음)
code="$(es -o /dev/null -w '%{http_code}' -I http://localhost:9200/yorijori.recipes)"
if [ "$code" = "200" ]; then
  echo "이미 있음 → 그대로 둠"
else
  # --data-binary @- : 표준 입력(아래 < 파일)을 그대로 본문으로 보냄
  es -X PUT http://localhost:9200/yorijori.recipes --data-binary @- < recipes-index.json; echo
fi

echo "확인: yorijori.recipes 가 green, docs.count 0 이면 정상 → 이제 Monstache 를 1개로 올리면 됨"
es 'http://localhost:9200/_cat/indices/yorijori.*?v&h=health,status,index,docs.count,store.size'
