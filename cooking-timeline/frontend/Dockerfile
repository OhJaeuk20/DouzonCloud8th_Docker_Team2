# ============================================================
# 요리조리 프론트엔드 이미지 (2단계 빌드, root 아닌 계정으로 실행)
#   1단계(build) : node 이미지에서 React 소스를 화면 파일(dist)로 빌드
#   2단계(run)   : nginx 이미지에 dist 만 담아서 서비스
# VM 때: 서버에 nginx 를 apt 로 설치하고 /var/www/yorijori 에 화면 파일을 복사
# 컨테이너: nginx + 화면 파일 + 설정 틀이 이미지 한 개에 들어 있어서 어느 서버에서 띄워도 같은 화면
# ============================================================

# ---------- 1단계: 빌드 ----------
# 팀 Harbor 의 원본으로 빌드. base/node:1.0 = 공식 node:24.22.3-alpine 그대로 (Node 24 LTS, alpine = 작은 리눅스)
FROM 192.168.0.224/base/node:1.0 AS build

# 컨테이너 안 작업 폴더
WORKDIR /app

# 패키지 목록만 먼저 복사 (소스만 바뀌면 아래 npm ci 는 캐시를 재사용해서 빌드가 빨라짐)
COPY frontend/package.json frontend/package-lock.json ./

# package-lock.json 에 적힌 버전 그대로 설치 (npm install 과 달리 버전이 바뀌지 않음)
RUN npm ci

# 나머지 소스 복사
COPY frontend/ ./

# 빌드 때 굳는 값. 브라우저가 Nginx 를 거치지 않고 이 주소의 백엔드(게이트웨이)를 직접 부름. 주소가 바뀌면 다시 빌드해야 함
ARG VITE_API_BASE=https://api.yorijori.kro.kr:8080
ENV VITE_API_BASE=${VITE_API_BASE}

# 화면 파일 생성 (결과는 /app/dist)
RUN npm run build

# ---------- 2단계: 실행 ----------
# 팀 Harbor 의 원본으로 빌드. base/nginx:1.0 = 공식 nginx:1.30.8-alpine 그대로
FROM 192.168.0.224/base/nginx:1.0

# 보안 업데이트: 공식 이미지에 들어 있는 OS 부품 중 Trivy 가 "고친 버전 있음"이라고 한 것을 새 버전으로 바꿈
# (베이스는 공식 그대로 두고 우리 이미지에서만 올림. root 로 실행해야 해서 아래 USER nginx 보다 먼저)
USER root
RUN apk upgrade --no-cache

# root 없이 돌리기 위한 준비 3가지 (이 줄만 root 로 실행됨)
#   ① nginx.conf 의 "user nginx;" 줄 삭제 : 이미 nginx 계정으로 시작하므로 계정을 바꿀 일이 없음
#   ② pid 파일 위치를 /tmp 로 변경 : 기본 위치 /run 은 root 만 쓸 수 있음
#   ③ nginx 가 써야 하는 폴더(설정 생성 위치, 임시 저장소)의 주인을 nginx 계정으로 변경
RUN sed -i -e '/^user /d' -e 's#^pid .*#pid /tmp/nginx.pid;#' /etc/nginx/nginx.conf \
 && chown -R nginx:nginx /etc/nginx/conf.d /var/cache/nginx

# nginx 설정 틀. 컨테이너가 시작될 때 /etc/nginx/conf.d/default.conf 로 복사됨
COPY nginx/default.conf.template /etc/nginx/templates/default.conf.template

# 1단계에서 만든 화면 파일만 가져옴 (node, node_modules 는 최종 이미지에 안 들어감)
COPY --from=build /app/dist /usr/share/nginx/html

# 여기부터 nginx 계정(uid 101)으로 실행. 컨테이너가 뚫려도 root 권한이 없음
USER nginx

# 컨테이너가 여는 포트 (문서용 표시). root 가 아니면 1024 아래 포트(80·443)를 못 열어서 8080·8443 사용
# 바깥에서는 compose 의 ports 가 VM 80 → 8080, VM 443 → 8443 으로 이어 줌
EXPOSE 8080 8443

# 30초마다 /healthz 를 불러 "떠 있다" 가 아니라 "응답한다" 를 확인
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD wget -q -O /dev/null http://127.0.0.1:8080/healthz || exit 1
