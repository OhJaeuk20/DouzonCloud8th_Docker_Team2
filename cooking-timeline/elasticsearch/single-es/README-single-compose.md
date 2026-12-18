# 요리조리 Docker Single 용 컨테이너 파일 (ES · 프론트) — 담당 김진형

12/13 worker1(192.168.0.221)에서 시험 포트로 띄워 확인한 파일입니다. Kibana 는 황시영 님 담당이라 들어 있지 않습니다.

## 폴더

| 폴더 | 파일 | 하는 일 |
|---|---|---|
| `es/` | `Dockerfile` | 공식 `elasticsearch:9.5.7` 에 nori 를 넣은 이미지 `yorijori-es:9.5.7-1` |
| | `docker-compose.yml` | 서비스 `elasticsearch`, 볼륨 `es-data`, 네트워크 `back-net`, 메모리 2g, healthcheck |
| | `.env.example` | 비밀번호 3개(관리자·백엔드 읽기·Monstache 쓰기)와 메모리 값. `.env` 로 복사해서 값 채움 |
| | `init-es.sh` · `init/recipes-index.json` | 빈 ES 에 역할 2개 · 계정 2개 · 색인 `yorijori.recipes`(nori 매핑)를 한 번 넣음 |
| `front/` | `Dockerfile` | node `24.22.3-alpine` 으로 빌드 → nginx `1.30.8-alpine` 에 화면 파일만 담은 `yorijori-front:0.6.0` (uid 101, root 아님) |
| | `docker-compose.yml` | 서비스 `front`, 80→8080 · 443→8443, 네트워크 `front-net`, 메모리 128m |
| | `nginx/default.conf.template` | https + `/api/v1/...` 를 백엔드 5개로 나눠 보냄(주소는 환경변수) |
| | `make-cert.sh` | 자체 서명 인증서를 `certs/` 에 만들고 키 주인을 uid 101 로 바꿈 |
| | `frontend/` | React 소스 (빌드 재료) |

## 12/14 변경 (강사 피드백: 루트 금지 + 권한 상승 차단)

- ES · 프론트 compose 둘 다 `security_opt: no-new-privileges:true` + `cap_drop: ALL`
- 프론트 소스를 12/14 최신(화면 0.8.5)으로 바꾸고 태그를 `0.8.5-nonroot` 로 변경 (꼬리표 없는 `0.8.5` 는 VM 용 root 이미지라 쓰지 않음)
- worker1 시험: 두 컨테이너 모두 healthy, `NoNewPrivs: 1`, `CapEff: 0000000000000000`(특수 권한 0개), 프론트 uid 101 · ES uid 1000, https 200, ES green
- 스웜(`docker stack deploy`)에서 `security_opt` 가 적용되는지는 미확인. 배포 뒤 `docker service inspect --format '{{json .Spec.TaskTemplate.ContainerSpec.Privileges}}' <서비스>` 로 확인할 것

## 띄우는 순서

```bash
# ES : 비밀번호를 채운 뒤 띄우고, healthy 가 되면 계정·색인을 넣음
cd es && cp .env.example .env && vi .env
docker compose up -d --build
./init-es.sh

# 프론트 : 서버 IP(CERT_IP)와 백엔드 컨테이너 이름 5개를 채운 뒤 인증서를 만들고 띄움
cd ../front && cp .env.example .env && vi .env
./make-cert.sh
docker compose up -d --build
```

## 팀 compose 에 합칠 때

- `services:` 아래 `elasticsearch:` 덩어리와 `front:` 덩어리를 그대로 옮깁니다. `build.context` 는 `./es`, `./front` 로 바꿉니다.
- `volumes:` 에 `es-data`, `networks:` 에 `front-net` · `back-net` 이 있어야 합니다(이미 있으면 그대로 씀).
- `.env` 의 변수 이름은 `ES_` · `FRONT_` · `ELASTIC_` 로 시작해서 다른 서비스와 겹치지 않습니다.
- 백엔드 API 컨테이너 5개는 `front-net`(프론트가 부름)과 `back-net`(DB · ES 를 부름) 둘 다에 붙어야 합니다.
- 백엔드가 ES 를 부르는 주소는 `http://elasticsearch:9200`, 계정은 `backend_reader` 입니다. VM 때의 `https://192.168.0.228:9200` + CA 인증서에서 바뀝니다.

## 확인 명령

```bash
docker ps --format '{{.Names}} {{.Status}}'            # elasticsearch · yorijori-front 가 (healthy) 인지
docker exec elasticsearch date                          # KST 로 나오는지
docker stats --no-stream elasticsearch yorijori-front   # 메모리 사용량 / 상한
curl -sk -o /dev/null -w '%{http_code}\n' https://127.0.0.1/   # 200 이면 화면이 나옴
docker compose down && docker volume ls | grep es-data  # 컨테이너를 지워도 es-data 가 남는지 (-v 는 붙이지 말 것)
```

## 12/13 시험 결과 (worker1, 시험 포트 18080 · 18443 · 19200)

| 확인 | 결과 |
|---|---|
| ES 버전 · 플러그인 | 9.5.7, `analysis-nori 9.5.7` |
| ES healthy 까지 | 40초 |
| nori 분석 | "매콤한 돼지고기볶음" → 매콤 · 돼지 · 고기 · 볶음 (worker6 VM 과 같음) |
| 계정 권한 | 비밀번호 없이 401, `backend_reader` 로 삭제 시도 403 |
| 볼륨 | `docker compose down` → `up` 뒤에도 문서 1건이 남음 |
| ES 메모리 | 1.25 ~ 1.39GiB / 2GiB |
| 프론트 실행 계정 | uid 101(nginx), master · worker 전부 nginx |
| 프론트 접속 | http → 301, https → 200(HTTP/2), `/timeline` 200 |
| 프론트 → 백엔드 5개 | 404 · 501 · 405 · 501 · 501 (백엔드가 답함 = 연결됨, 기능은 구현 전) |
| 프론트 → ES | 이름을 못 찾음 (`front-net` 과 `back-net` 이 분리됨) |
| 프론트 메모리 | 8.6MiB / 128MiB |
