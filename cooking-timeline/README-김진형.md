# 김진형 파트 (프론트 · MongoDB · Elasticsearch · 백업 · 보안 시연)

| 폴더 | 들어 있는 것 |
|---|---|
| frontend/ | 화면(React 18.3.1 + Vite 5.4.21) 소스, nginx 설정, Dockerfile, docker-compose.yml. 스웜 이미지 app/cooking-web:1.2 를 만든 소스 |
| mongodb/backup/ | mongo-backup.sh (worker4, 매일 03:00 cron), rto-test.sh (대표 강제종료 RTO 측정), primary-back.sh (대표를 mongo2 로 되돌림) |
| elasticsearch/single-es/ | 서버 1대 시험용 ES docker-compose · Dockerfile · 색인 설정 |
| elasticsearch/swarm/ | 스웜 ES 초기화(init-es-swarm.sh), 색인 설정, Monstache 설정 예시, 보안 점검 스크립트 |
| elasticsearch/backup/ | es-backup.py (worker6, 매일 03:30 cron, 복원 시험 포함) |
| image-backup/ | image-backup.sh + images.txt (worker1, 매시 10분 cron, Harbor 이미지 tar 백업) |
| security-demo/ | Trivy · Harbor 차단 시연용 취약판(vuln) · 고친판(fixed) |

- 스웜 스택 파일(몽고 3대 + ES + Monstache + 프론트)은 `infra/swarm/stack-mongo-es-front.yml` 에 이미 있음 (실제 배포본).
- 비밀번호 · 인증서 · .env 는 넣지 않음. 각 폴더의 `.env.example` · `*.example.toml` 을 복사해서 값을 채움.
- security-demo/vuln/config.py 의 키 값은 자리표시로 바꿈 (GitHub 가 AWS 키 모양을 막음).