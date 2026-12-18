# 요리조리 스웜 스택 조각 (몽고 · ES · Monstache · 프론트) — 담당 김진형

`stack.yml` 하나에 서비스 6개(mongo1~3, elasticsearch, monstache, frontend)가 들어 있습니다. 팀 스택 파일로 합칠 때는 맨 위의 `x-` 덩어리와 `services` · `volumes` · `networks` · `secrets` 아래 내용을 함께 옮깁니다.

## 어디까지 확인했나 (12/16)

| 확인한 것 | 결과 |
|---|---|
| `docker stack config` 문법 검사 | 통과 |
| worker1 에서 빈 데이터로 6개를 켬 (스웜이 아니라 compose 로) | 6개 모두 healthy, 전부 root 아님, 한국 시간 |
| 몽고 3대 복제 | PRIMARY 1대, SECONDARY 2대. 로그인 없이는 못 읽음 |
| 몽고에 넣은 레시피가 ES 에서 검색되나 | 켜기 전에 넣은 것, 켠 뒤에 넣은 것 둘 다 "찌개"로 나옴 |
| 프론트에서 ES 로 가는 길 | 없음 (이름을 못 찾음) |

**아직 확인하지 않은 것**: 실제 스웜 배포. worker1 · 4 · 6 은 아직 스웜에 들어가 있지 않습니다. 서버 고정, 서버끼리 overlay 통신, secret 파일의 주인 · 권한, 프론트 2개로 나누기는 스웜에서만 시험할 수 있습니다.

## 어느 서버에 무엇이 켜지나 (팀 배치 계획, 12/16)

| 내 서비스 | 서버 | 라벨 | 네트워크 |
|---|---|---|---|
| `frontend` 2개 | worker1 · worker2 (1개씩) | `tier=app` | `front_net` |
| `mongo1` | worker4 | `tier=db1` | `db_net` |
| `mongo2` (PRIMARY) | worker5 | `tier=db2` | `db_net` |
| `mongo3` | worker6 | `tier=db3` | `db_net` |
| `elasticsearch` 1개 | worker6 | `tier=db3` | `db_net` |
| `monstache` 1개 | worker6 | `tier=db3` | `db_net` |

계획과 다르게 한 것은 없습니다. 이 계획에 맞춘 스택은 문법 검사(`docker stack config`)만 통과했고, 실제 배포는 아직 하지 않았습니다.

## 켜는 순서

### 0. 스웜 켜기 (**팀 동의 전에는 하지 않음**)

```bash
# 매니저로 정한 서버에서 한 번. 출력에 나오는 join 명령을 나머지 서버에서 실행 (토큰은 캡처하지 않음)
docker swarm init --advertise-addr <매니저 IP>
# 매니저에서: 서버가 모두 Ready 인지
docker node ls
```

서버끼리 열려 있어야 하는 포트: 2377/tcp(관리), 7946/tcp·udp(서로 확인), 4789/udp(컨테이너 통신).

### 0-1. ES 이미지 9.5.8 (12/16 완료)

Kibana 9.5.7 에 CRITICAL 취약점이 1개 있어서 Kibana 를 9.5.8 로 올리고(황시영), ES 도 같은 버전으로 맞췄습니다. Harbor 의 `base/elasticsearch:1.1`(공식 9.5.8)과 `app/cooking-search:1.1`(+ nori 9.5.8)입니다. `stack.yml` 은 1.1 을 씁니다. 1.0(9.5.7)은 되돌릴 때를 위해 남겨 두었습니다.

옮기기 전 백업: 12/16 20:14 에 132,159건을 받아 시험 색인에 복원했고, 내용이 모두 같았습니다. 파일은 worker6 `~/Project/backup/es/` 와 PC `D:\도커프로젝트\backup\es\` 의 `yorijori.recipes_20261216_201436.ndjson.gz` 입니다. worker6 의 파일은 7일 뒤 자동으로 지워지고 PC 파일은 남습니다.

### 1. 라벨과 네트워크 (매니저에서 팀이 한 번만)

이미 만들어져 있으면 건너뜁니다. `docker network ls` 와 `docker node inspect worker1 -f '{{.Spec.Labels}}'` 로 확인합니다.

```bash
# 서버에 이름표 붙이기. 내 스택은 이 이름표를 보고 켤 서버를 고름
docker node update --label-add tier=app worker1
docker node update --label-add tier=app worker2
docker node update --label-add tier=db1 worker4
docker node update --label-add tier=db2 worker5
docker node update --label-add tier=db3 worker6
# 화면 쪽 네트워크. attachable = 스웜 밖에서 잠깐 켠 컨테이너도 붙을 수 있음
docker network create -d overlay --attachable --subnet 10.10.10.0/24 --gateway 10.10.10.1 front_net
# DB 쪽 네트워크. internal = 인터넷과 서버 밖으로 오가는 길이 없음
# --attachable 은 팀 계획에 없음 → 추가 제안. 없으면 몽고 백업 컨테이너(매일 03:00)가 이 네트워크에 못 붙음
docker network create -d overlay --internal --attachable --subnet 10.10.30.0/24 --gateway 10.10.30.1 db_net
```

### 2. secret 5개 (매니저에서 한 번)

```bash
# 몽고 열쇠 파일. 새로 만들지 말고 worker4 에 있는 것을 그대로 씀
ssh kevin@192.168.0.226 'cat ~/Project/yorijori-mongo/mongo-keyfile' | docker secret create mongo_keyfile -
# ES 관리자 비밀번호. 맨 앞 공백 한 칸 = 명령 기록에 안 남김
 printf '%s' '비밀번호' | docker secret create es_elastic_password -
# monstache.config.example.toml 을 복사해 비밀번호를 채운 파일. 넣은 뒤 파일은 지움
docker secret create monstache_config monstache.config.toml
# 프론트 인증서와 개인 키
docker secret create front_tls_crt yorijori-front.crt
docker secret create front_tls_key yorijori-front.key
# 확인: 이름 5개가 보이면 됨
docker secret ls
```

### 3. 몽고 끄고 볼륨 2개 옮기기 (worker4 → worker5 · worker6)

**팀과 시간을 정하고, 몽고 백업이 성공한 것을 본 뒤에 합니다.** 지금 몽고 3개의 데이터는 모두 worker4 디스크에 있습니다(1개에 약 1.3GB). 끄는 순간부터 새 몽고가 켜질 때까지 사이트의 레시피가 안 나옵니다. 아래 복사 명령은 아직 시험하지 않았습니다.

```bash
# worker4: 끄기만 함. 컨테이너도 볼륨도 남음. down -v 는 레시피가 지워지므로 쓰지 않음
cd ~/Project/yorijori-mongo && docker compose stop
# worker4: 멈춘 2번 볼륨을 묶어서 worker5 의 같은 이름 볼륨에 풀기 (원본은 worker4 에 그대로 남음)
docker run --rm --user 0 --entrypoint tar -v yorijori-mongo_mongo2-data:/d:ro 192.168.0.224/base/mongo:1.0 -C /d -cf - . \
  | ssh kevin@192.168.0.227 'docker run -i --rm --user 0 --entrypoint tar -v yorijori-mongo_mongo2-data:/d 192.168.0.224/base/mongo:1.0 -C /d -xpf -'
# worker4: 3번 볼륨은 worker6 으로
docker run --rm --user 0 --entrypoint tar -v yorijori-mongo_mongo3-data:/d:ro 192.168.0.224/base/mongo:1.0 -C /d -cf - . \
  | ssh kevin@192.168.0.228 'docker run -i --rm --user 0 --entrypoint tar -v yorijori-mongo_mongo3-data:/d 192.168.0.224/base/mongo:1.0 -C /d -xpf -'
```

몽고는 이제 `27017` 을 서버 밖으로 열지 않습니다. **백엔드와 컨슈머도 같은 시간에 `db_net` 으로 들어와야** 레시피가 나옵니다.

### 4. 배포 (매니저)

```bash
# 예시를 복사해 값을 확인
cp .env.example .env
# stack deploy 는 .env 를 스스로 읽지 않으므로 먼저 셸에 올림
set -a; . ./.env; set +a
# --with-registry-auth = 매니저의 Harbor 로그인을 다른 서버에도 넘겨서 이미지를 받게 함
docker stack deploy --with-registry-auth -c stack.yml yorijori
# 확인: mongo1~3 과 elasticsearch 1/1, frontend 2/2, monstache 0/0
docker stack services yorijori
# 안 켜지면 이유 보기
docker service ps --no-trunc yorijori_mongo1
```

### 5. ES 색인 틀 넣고 Monstache 켜기

```bash
# worker6 에서: 계정 2개와 색인 틀을 넣음 (init-es-swarm.sh 와 recipes-index.json 을 같은 폴더에 둠)
 BACKEND_READER_PASSWORD='...' MONSTACHE_WRITER_PASSWORD='...' ./init-es-swarm.sh
# 매니저에서: .env 의 MONSTACHE_REPLICAS 를 1 로 바꾼 뒤 4번 배포를 다시 함
```

순서를 바꾸면 안 됩니다. Monstache 가 먼저 쓰면 ES 가 틀을 마음대로 만들어서 한국어 검색이 안 됩니다.

### 6. 확인

```bash
# worker4: PRIMARY 1대, SECONDARY 2대인지. 비밀번호는 물어볼 때 입력
docker exec -it $(docker ps -q -f name=yorijori_mongo1) mongosh -u 관리자계정 -p --eval 'rs.status().members.map(m=>m.name+" "+m.stateStr)'
# worker6: ES 레시피 수가 몽고와 같은지 (12/16 아침 기준 132,159건)
docker exec $(docker ps -q -f name=yorijori_elasticsearch) sh -c 'curl -s -u elastic:$(cat /run/secrets/es_elastic_password) localhost:9200/yorijori.recipes/_count'
# 시험 포트로 화면이 나오는지 (200)
curl -sk -o /dev/null -w '%{http_code}\n' https://192.168.0.221:18443/
```

### 7. 사이트를 스웜 프론트로 바꾸기 (구본겸과 같이)

1. `haproxy-front` 를 `front_net` 에 붙이고, 보내는 곳을 `tasks.frontend:8443` (https, `ssl verify none`)으로 바꿉니다.
2. `https://yorijori.kro.kr` 이 나오는지 봅니다.
3. 잘 나오면 worker1 의 VM Nginx 를 끕니다(sudo 필요). 안 나오면 haproxy 설정을 되돌립니다. VM Nginx 는 그때까지 켜 둡니다.

### 8. 보안 점검 (배포한 뒤, 서버마다)

```bash
# 컨테이너마다 실제 적용된 권한을 표로 봄. 아무것도 바꾸지 않음. 비밀번호 값은 안 나옴
./security-check.sh yorijori
```

| 캡처 | 명령 | 꼭 보여야 할 것 |
|---|---|---|
| ① 서버 묶음 | `docker node ls` | 서버 모두 Ready, 매니저가 누구인지 |
| ② 서비스 | `docker stack services yorijori` | mongo1~3 · elasticsearch · monstache 1/1, frontend 2/2 |
| ③ 권한 표 | `./security-check.sh yorijori` | UID 가 0 이 아님, CAPEFF 0, NONEWPRIV 는 0 이 정상(스웜이 지원하지 않음), PASSWORD_ENV `-` |
| ④ 비밀 보관함 | `docker secret ls` | 이름만 보이고 값은 안 보임 |
| ⑤ 길 막기 | `docker exec <frontend 컨테이너> getent hosts elasticsearch; echo $?` | 0 이 아님 (화면에서 ES 로 못 감) |
| ⑥ 이미지 검사 | Harbor 화면의 `app/cooking-web` | 1.1 과 1.2 의 숫자 차이 (Trivy 39개 → 6개) |

### 9. VM 에 직접 깐 것 끄기 (맨 마지막, 김진형 확인 뒤)

스웜 쪽이 정상이고 백엔드가 새 ES · 몽고 주소로 바뀐 것을 본 뒤에 하나씩 끕니다. `stop` 은 끄기만 하고 지우지 않으므로 `start` 로 되돌릴 수 있습니다.

1. worker6 의 Monstache: 스웜 Monstache 가 켜진 뒤. 새 레시피가 스웜 ES 에 들어오는지 본 다음
2. worker6 의 Elasticsearch: 사이트 검색이 스웜 ES 로 나오는지 본 다음
3. worker1 의 Nginx: 위 7번에서 함께 처리

## 되돌리기 (몽고)

```bash
# 스택을 내림. 볼륨은 지워지지 않음
docker stack rm yorijori
# worker4: 옛 몽고를 다시 켬. 새 몽고에서 바뀐 내용은 worker4 의 2 · 3번 볼륨에 없지만 mongo1 에서 다시 받아 옴
cd ~/Project/yorijori-mongo && docker compose start
```

## 같이 바꿔야 하는 것

- **몽고 백업 스크립트(worker4)**: `NETWORK="yorijori-mongo_back-net"` 을 `db_net` 으로 바꿔야 합니다. `db_net` 을 `--attachable` 로 만들지 않으면 붙을 수 없어서 매일 03:00 백업이 실패합니다.
- **ES 백업 스크립트(worker6)**: VM 의 ES 를 부르고 있습니다. 스웜 ES 는 9200 을 밖에 열지 않으므로 부르는 방법을 고쳐야 합니다.
- **백엔드**: ES 주소를 `http://elasticsearch:9200` 으로, 몽고 주소를 `mongo1:27017,mongo2:27017,mongo3:27017` 로 바꾸고 `db_net` 에 붙입니다. 그 전까지는 VM 의 ES 를 끄면 안 됩니다.

## 알고 있어야 할 것

- 몽고 3대가 worker4 · 5 · 6 에 나뉘어 있어서 서버 1대가 꺼져도 나머지 2대가 이어서 일합니다. (지금은 3대가 모두 worker4 에 있어서 worker4 가 꺼지면 전체가 멈춥니다.)
- secret 은 내용을 고칠 수 없습니다. 새 이름으로 만들고 `stack.yml` 의 이름을 바꿔 다시 배포합니다.
- 권한 상승 차단(`no-new-privileges`)은 쓰지 않습니다 (12/16 결정). 스웜은 스택 파일의 `security_opt` 를 무시합니다(Docker 29.10.1 에서 `Ignoring unsupported options: security_opt` 확인). 서버 설정(`daemon.json`)에 넣으면 켤 수 있지만 Docker 를 재시작해야 해서 하지 않습니다. 그래서 배포한 컨테이너의 `NoNewPrivs` 는 0 이 정상입니다. 대신 root 가 아닌 계정으로 켜고 특수 권한을 전부 뺐습니다(`cap_drop: ALL`).
