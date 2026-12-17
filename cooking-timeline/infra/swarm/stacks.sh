#!/usr/bin/env bash
# 전체 스택 일괄 up/down. manager1에서 직접 실행한다(이 노드의 ~/*.yml 파일을 그대로 쓴다).
# 사용법 (manager1에서):
#   ./stacks.sh up
#   ./stacks.sh down
#   TAG=1.8 ./stacks.sh up   # backend 이미지 태그를 바꿔서 올릴 때
#
# 순서는 CLAUDE.md 3-3절/README.md 3단계의 의존 관계를 따른다.
#   up   : redis -> db -> yorijori -> cooking-backend -> cooking-edge -> kafka -> mon -> agent
#   down : 그 반대
#
# manager1의 실제 파일 이름이 이 저장소의 infra/swarm/*.yml과 다른 것들이 있다
# (stack-edge-partial.yml, stack-kafka-only.yml 등 — 전 담당자가 부분 배포한 흔적).
# 이 스크립트는 "지금 manager1에 있는 그 파일"을 기준으로 한다.

set -euo pipefail

ACTION="${1:-}"
if [[ "$ACTION" != "up" && "$ACTION" != "down" ]]; then
  echo "사용법: $0 up|down" >&2
  exit 1
fi

# backend는 .env를 안 읽으므로 직접 넘긴다. 비밀번호가 아니라 레지스트리 경로일 뿐이다.
REGISTRY="${REGISTRY:-192.168.0.224/app}"
IMAGE_PREFIX="${IMAGE_PREFIX:-cooking}"
TAG="${TAG:-1.7}"

STACK_DIR="$HOME"

# "스택이름:파일:env여부" 순서대로. backend만 레지스트리 값이 필요하다.
UP_LIST=(
  "redis:stack-redis.yml:no"
  "db:stack-db.yml:no"
  "yorijori:stack-mongo-es-front.yml:no"
  "cooking-backend:stack-backend.yml:yes"
  "cooking-edge:stack-edge-partial.yml:no"
  "kafka:stack-kafka-only.yml:no"
  "mon:stack-mon.yml:no"
  "agent:stack-agent.yml:no"
)

if [[ "$ACTION" == "up" ]]; then
  for entry in "${UP_LIST[@]}"; do
    name="${entry%%:*}"; rest="${entry#*:}"; file="${rest%%:*}"; needs_env="${rest#*:}"
    echo "== up: $name ($file) =="
    if [[ "$needs_env" == "yes" ]]; then
      REGISTRY="$REGISTRY" IMAGE_PREFIX="$IMAGE_PREFIX" TAG="$TAG" \
        docker stack deploy --with-registry-auth -c "$STACK_DIR/$file" "$name"
    else
      docker stack deploy --with-registry-auth -c "$STACK_DIR/$file" "$name"
    fi
  done
  echo "== 전체 up 완료, 상태 확인 =="
  docker stack ls
else
  # down은 up의 역순
  for ((i=${#UP_LIST[@]}-1; i>=0; i--)); do
    entry="${UP_LIST[$i]}"
    name="${entry%%:*}"
    echo "== down: $name =="
    docker stack rm "$name" || true
  done
  echo "== 전체 down 완료, 상태 확인 (잔여 컨테이너는 수 초 뒤 사라짐) =="
  docker stack ls
  docker service ls
fi
