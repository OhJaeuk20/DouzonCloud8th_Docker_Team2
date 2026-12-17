#!/usr/bin/env bash
# 자체 서명 인증서 만들기 (도메인 없는 내부 IP 라서 공인 인증서를 받을 수 없음)
# 사용: ./make-cert.sh   → certs/yorijori-front.crt (인증서, 공개) / certs/yorijori-front.key (개인 키, 비밀)
# 서버 IP 가 바뀌면 다시 만들어야 함 (브라우저가 인증서 안의 IP 와 접속 주소를 대조함)

# 중간에 에러가 나면 바로 멈춤
set -euo pipefail

# 이 스크립트가 있는 폴더로 이동 (어디서 실행해도 같은 결과)
cd "$(dirname "$0")"

# .env 에서 CERT_IP 값을 읽음
CERT_IP="$(grep -E '^CERT_IP=' .env | cut -d= -f2)"

# 인증서 폴더 생성. 컨테이너 안 nginx 계정이 들어올 수 있어야 해서 755
mkdir -p certs
chmod 755 certs

# 인증서 + 개인 키 생성
#   -x509            : 인증 기관 없이 스스로 서명
#   -newkey rsa:2048 : 2048비트 RSA 키를 새로 만듦
#   -nodes           : 개인 키에 암호를 걸지 않음 (nginx 가 시작할 때 암호를 물어보지 않게)
#   -days 365        : 1년 유효
#   -subj            : 인증서 이름표 (CN = 접속 주소)
#   subjectAltName   : 브라우저가 실제로 대조하는 주소 목록 (IP, 컨테이너 이름, localhost)
#   CA:FALSE · keyUsage · extendedKeyUsage : 이 서버 전용, 웹 서버 인증 용도로만 (PC 에 신뢰 등록해도 안전)
openssl req -x509 -newkey rsa:2048 -nodes -days 365 \
  -keyout certs/yorijori-front.key \
  -out certs/yorijori-front.crt \
  -subj "/C=KR/O=Team2/CN=${CERT_IP}" \
  -addext "subjectAltName=IP:${CERT_IP},DNS:yorijori-front,DNS:localhost,IP:127.0.0.1" \
  -addext "basicConstraints=critical,CA:FALSE" \
  -addext "keyUsage=critical,digitalSignature,keyEncipherment" \
  -addext "extendedKeyUsage=serverAuth"

# 인증서는 누구나 읽어도 됨
chmod 644 certs/yorijori-front.crt

# 개인 키의 주인을 컨테이너 안 nginx 계정(uid 101)으로 바꾸고 그 계정만 읽게 함 (400)
# 왜: 컨테이너가 root 가 아니라 uid 101 로 돌아서, 주인이 아니면 키를 못 읽어 nginx 가 시작하지 못함
# sudo 없이 하려고 잠깐 쓰고 버리는 컨테이너(--rm)의 root 로 주인을 바꿈
docker run --rm -v "$PWD/certs:/c" nginx:1.30.8-alpine \
  sh -c 'chown 101:101 /c/yorijori-front.key && chmod 400 /c/yorijori-front.key'

# 결과 확인: 이름표, 유효 기간, 주소 목록, 파일 주인
openssl x509 -in certs/yorijori-front.crt -noout -subject -dates -ext subjectAltName
ls -ln certs
