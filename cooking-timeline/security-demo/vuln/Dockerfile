# ===== 취약판 (yorijori-secdemo:1.0-vuln) — 일부러 잘못 만든 시연용 이미지 =====
# 실제 서비스에 쓰지 말 것. 아래 비밀값은 전부 무작위로 만든 가짜이며 실제 계정과 무관하다.

# [취약 1] 2021-12 에 지원이 끝난 파이썬 3.6 + 오래된 데비안 전체판 → 보안 패치가 더 안 나와 취약점(CVE)이 쌓여 있다
FROM python:3.6

# 앱 파일을 둘 폴더
WORKDIR /app

# [취약 2] 비밀값(가짜 AWS 키)이 적힌 config.py 를 이미지 안에 그대로 복사 → 이미지를 받은 사람 누구나 파일을 열어 볼 수 있다
COPY config.py app.py ./

# [취약 3] 비밀번호를 ENV 로 이미지에 박음 → docker history / docker inspect 에 값이 그대로 남고, 지워도 이전 층에 남는다 (가짜 값)
ENV DB_PASSWORD=FAKE-fiwdwkg1twq3h1c6

# 앱이 듣는 포트 (문서용 표시)
EXPOSE 8000

# [취약 4] USER 지정이 없음 → 컨테이너 안 프로세스가 root(uid 0)로 실행된다. 앱이 뚫리면 공격자가 컨테이너 안 root 권한을 갖는다
CMD ["python", "app.py"]
