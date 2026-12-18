#!/usr/bin/env bash
# 새로 띄운 ES 컨테이너에 "역할 2개 + 계정 2개 + 색인 틀"을 넣는 스크립트 (한 번만 실행)
# 왜 필요한가: VM 의 ES 에 만들어 둔 계정·색인은 VM 디스크에 있음. 새 컨테이너의 es-data 볼륨은 비어 있음
# 사용: ./init-es.sh        (ES 가 healthy 가 된 뒤에 실행. 두 번 실행해도 색인은 덮어쓰지 않음)
# 레시피 문서는 이 스크립트가 넣지 않음 → Monstache 가 몽고에서 읽어 와서 채움

# 중간에 에러가 나면 바로 멈춤
set -euo pipefail
# 이 스크립트가 있는 폴더로 이동 (.env 와 init/ 폴더를 찾기 위해)
cd "$(dirname "$0")"

# .env 에서 값 3개를 읽음 (화면에는 찍지 않음)
ELASTIC_PASSWORD="$(grep -E '^ELASTIC_PASSWORD=' .env | cut -d= -f2-)"
BACKEND_READER_PASSWORD="$(grep -E '^BACKEND_READER_PASSWORD=' .env | cut -d= -f2-)"
MONSTACHE_WRITER_PASSWORD="$(grep -E '^MONSTACHE_WRITER_PASSWORD=' .env | cut -d= -f2-)"

# 컨테이너 안의 curl 로 ES 를 부르는 함수 (VM 에 9200 을 안 열어도 동작)
#   -i : 파일 내용을 표준 입력으로 넘길 수 있게 함
es() { docker exec -i elasticsearch curl -s -u "elastic:${ELASTIC_PASSWORD}" -H 'Content-Type: application/json' "$@"; }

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
  echo "이미 있음 → 그대로 둠 (다시 만들려면 사람이 직접 지워야 함)"
else
  # --data-binary @- : 표준 입력(아래 < 파일)을 그대로 본문으로 보냄
  es -X PUT http://localhost:9200/yorijori.recipes --data-binary @- < init/recipes-index.json; echo
fi

echo "확인: 색인 목록 (yorijori.recipes 가 green, docs.count 0 이면 정상)"
es 'http://localhost:9200/_cat/indices/yorijori.*?v&h=health,status,index,docs.count,store.size'
