# Swarm 스택 인수 정리 (2026-12-17)

전 스택 담당자가 남긴 파일을 읽고 정리한 것이다. **실제 서버 상태는 확인하지 못했다**(클라우드 세션은 내부망에 접속 불가). 파일 내용만으로 판단한 부분은 "추정"이라고 적었다.

## 파일

| 파일 | 담당 | 내용 |
|---|---|---|
| `../backend/stack.yml` | 오재욱 | 백엔드 5개 서비스(auth·recipe·timeline·meal·store). 스택 이름 `cooking-backend` |
| `stack-edge-kafka.yml` | 구본겸 | haproxy-front(master·standby), haproxy-be, Kafka 3, producer, consumer-mongo·consumer-maria |
| `stack-mongo-es-front.yml` | 김진형 | mongo1~3, elasticsearch, monstache, frontend(처음엔 mongo·monstache replicas 0) |
| `stack-db.yml` | 황시영 | mariadb1(worker4)·mariadb2(worker5)·maxscale(worker2) |
| `stack-mon.yml` | 황시영 | prometheus, alertmanager, loki, grafana, tempo, kibana, ai-diagnosis (worker3 고정) |
| `stack-agent.yml` | 황시영 | Alloy(global) + worker4·5 전용 2개. **시험 필요**(privileged·pid host 제거) |
| `prev-owner-worklog.txt` | 전 담당자 | 시크릿 21개 생성·네트워크 재생성 기록. 비밀번호는 `<팀 공용 비밀번호>`로 지웠다 |

비밀 값은 어느 파일에도 없다(시크릿 이름만 있음). 팀 비밀번호는 저장소에 올리지 않는다.

## 전 담당자가 한 것 / 안 한 것
- 한 것: manager1에 시크릿 21개, 네트워크 `db_net`(`--internal --attachable`, 10.10.30.0/24)·`mon_net`(internal 해제, 10.10.50.0/24) 재생성, `back_net`(10.10.20.0/24)은 구본겸이 생성, monstache_config 2줄 교정(`directConnection=true`→`replicaSet=rs-yorijori`, ES 인증서 줄 주석), 기존 compose haproxy 정지·포트 해제 확인 절차.
- 안 한 것(기록상): 실제 `docker stack deploy`. 이미 일부를 올렸을 수 있으므로 **현황 확인이 먼저**.

필요한 네트워크 5개: `front_net`, `back_net`, `kafka_net`, `db_net`, `mon_net` (모두 external). 필요한 노드 라벨: worker1·2·3 `backend=true`, worker1 `lb=master`, worker2 `lb=standby`, worker1·2 `tier=app`, worker3 `tier=mon`, worker4~6 `tier=db1~3`·`mq=1~3`. 라벨이 없으면 서비스가 어디에도 뜨지 않는다.

## 1단계: 현황 확인 (manager1, 읽기 전용)

```bash
docker node ls -q | xargs docker node inspect --format '{{.Description.Hostname}} {{.Spec.Availability}} {{.Spec.Labels}}'
docker stack ls; docker service ls
for n in front_net back_net kafka_net db_net mon_net; do docker network inspect $n --format '{{.Name}} internal={{.Internal}} attachable={{.Attachable}} {{range .IPAM.Config}}{{.Subnet}}{{end}}'; done
docker secret ls -q | wc -l        # 21이어야 함
```

Harbor(`192.168.0.224`)의 `app`·`base` 프로젝트에 아래 이미지가 있는지 웹 UI에서 확인한다.
- `base`: kafka:3.7.2, mongo:1.0, monstache:1.0, mariadb:1.0, maxscale:1.1, alloy:1.0, prometheus·alertmanager·loki·grafana·tempo:1.0, kibana:1.1
- `app`: haproxy-front:4.0, haproxy-be:3.0, kafka-producer:2.0, kafka-consumer:2.0, cooking-search:1.1, cooking-web:1.2, ai-diagnosis:1.0, cooking-auth·recipe·timeline·meal·store

## 2단계: 백엔드 스택 먼저
- 무상태이고 포트를 열지 않아서 기존 compose(worker2 8001~8005)와 병행 가능, 롤백이 쉽다. DB는 MaxScale(worker2:3306), ES는 기존 주소(192.168.0.228)를 그대로 쓰므로 다른 담당자를 기다릴 필요가 없다.
- **`docker stack deploy`는 `.env`를 읽지 않는다.** 안 넘기면 이미지가 `local/cooking-auth:dev`가 된다. 필요한 3개만 직접 넘긴다(`.env` 전체를 불러오면 비밀번호가 환경변수로 노출됨).
- 이미지 `1.3`은 12-16 18시 빌드다. 12-17 07:58에 recipe 코드(ES `image_url` 누락 수정)가 바뀌었으므로 5개 서비스를 새 태그(예: 1.4)로 다시 빌드·push한 뒤 그 태그로 배포한다.

```bash
# worker2: 스택 파일을 manager1로 복사 (git pull 후)
scp ~/Project/cooking-timeline/backend/stack.yml kevin@192.168.0.220:~/stack-backend.yml
# manager1: 배포
REGISTRY=192.168.0.224/app IMAGE_PREFIX=cooking TAG=1.4 docker stack deploy --with-registry-auth -c ~/stack-backend.yml cooking-backend
# manager1: 상태·실패 사유(ERROR 열)
docker stack ps cooking-backend --no-trunc
```
성공 기준: 서비스가 `2/2`처럼 모두 올라오고 노드의 `docker ps`에 `(healthy)`가 보인다(이미지에 `/api/v1/health` 헬스체크 포함, 컨테이너 포트 8000).

## 3단계: 배포 순서와 의존성

| 순서 | 스택 | 담당 | 메모 |
|---|---|---|---|
| 1 | backend | 오재욱 | 위 2단계 |
| 2 | haproxy-front·be | 구본겸 | 포트를 열지 않은 overlay 전용이라, 서비스 이름(`cooking-backend_auth:8000` 형태)을 전달하고 haproxy 설정을 바꿔야 연결됨 |
| 3 | stack-db | 황시영 | 데이터가 살아 있음. 기존 compose를 먼저 내려야 함(같은 data 폴더·3306 충돌). 위험도 가장 높음 |
| 4 | stack-mongo-es-front | 김진형 | 파일 머리말의 1~6번 순서대로 |
| 5 | Kafka·producer·consumer | 구본겸 | **3·4번 뒤에.** consumer-maria는 `maxscale`, consumer-mongo는 `mongo1~3` 이름을 `db_net`에서 찾는데 그때까지 overlay에 없음 |
| 6 | stack-mon, stack-agent | 황시영 | Alloy는 서버 1대에서 먼저 시험. 기존 compose Alloy를 먼저 내려야 함. 매니저 3대는 Drain이라 compose Alloy 유지 |

## 배포 전에 확인할 곳 (우선순위)
1. **MaxScale·MariaDB 복제가 끊길 수 있다(추정).** `db_net`은 internal이라 바깥(192.168.0.x)으로 나가는 길이 없다. `maxscale.cnf`의 서버 주소나 복제의 `MASTER_HOST`가 IP나 `worker4`이면 연결이 안 된다. `mariadb1`·`mariadb2` 서비스 이름으로 바꿔야 한다. 전환 직후 `SHOW SLAVE STATUS\G`, `maxctrl list servers`로 확인.
2. **ES를 Swarm으로 옮기면 백엔드도 바꿔야 한다.** 새 ES는 포트를 열지 않고 `db_net`에서 `http://elasticsearch:9200`으로만 접근한다. recipe 서비스의 `ES_URL`을 바꾸고 `db_net`에도 붙여야 한다(지금 `back_net`만). 새 ES에 읽기 전용 계정 `backend_reader`가 있고 비밀번호가 `es_password` 시크릿과 같은지, 색인 틀(`init-es-swarm.sh`)에 `image_url`이 있는지 확인. (설계서 v1.3의 ES 칸 목록에는 `image_url`이 없었다.)
3. recipe 2개가 모두 worker2에 뜬다(worker2 고정). 인기 영상 파일(`trending.json`)이 worker2에만 있어서 둔 임시 조치. 처음엔 그대로 두고 이후 공유 방법을 정한다.
4. backend 제약이 `backend==true`라 worker3(모니터링 서버)에도 뜰 수 있다. 많이 올라가면 `tier==app`으로 바꾼다.
5. worker6 메모리가 빠듯하다. 한도 합계 약 4.8G(kafka 1G + mongo 0.5G + ES 2G + monstache 0.5G + consumer 0.5G + Alloy 0.3G) + compose Redis + OS, 노드는 6G.
6. Redis는 어느 스택에도 없다. 지금처럼 worker6 compose 유지 여부를 팀이 정해야 한다.
7. bind mount 경로가 노드에 먼저 있어야 한다(Swarm은 만들지 않고 실패). 예: worker2 `/home/kevin/Project_producer`(uid 1000). 몽고 볼륨 `yorijori-mongo_mongo2-data`·`mongo3-data`는 worker5·6에 복사해 두어야 한다.
8. Alloy: `privileged`·`pid: host`가 빠졌다. 컨테이너 수치(cAdvisor)·journal 로그가 다 들어오는지 시험 필요(작성자도 추정이라고 표시).

## 보안
- 작업 기록 원본에 팀 공용 비밀번호가 평문으로 있었고, Harbor 관리자·몽고 writer·ES elastic이 같은 값이다. 저장소에는 지운 버전만 올렸다.
- 시크릿은 값을 바꿀 수 없다. 바꾸려면 새 이름으로 만들어 서비스에 다시 붙인다(발표·시연 뒤에 처리).
- `printf '비밀번호' | docker secret create ...`는 셸 history에 남는다. 해당 서버에서 정리한다.

## 이 정리에서 못 본 파일
`README.md`, `init-es-swarm.sh`, `secrets-create.sh`(각 스택 zip 안), `maxscale.cnf`, haproxy 설정, `config.alloy`. 1번과 2번을 확실히 보려면 `maxscale.cnf`의 서버 주소 부분과 `init-es-swarm.sh`가 필요하다.
