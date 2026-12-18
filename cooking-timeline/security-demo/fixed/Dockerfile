# ===== 고친판 (yorijori-secdemo:1.1-fixed) — 취약판의 4가지를 고친 이미지 =====

# [고침 1] 지원 중인 파이썬을 패치 버전까지 고정(3.14.11) + 꼭 필요한 패키지만 든 slim → 취약점 수와 이미지 크기가 줄고, 언제 빌드해도 같은 베이스가 된다
FROM python:3.14.11-slim-trixie

# [고침 4] 일반 계정 app(uid 10001)을 만든다. 홈 폴더·로그인 셸 없이 → 이 계정으로는 로그인도 패키지 설치도 못 한다
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app

# 앱 파일을 둘 폴더
WORKDIR /app

# [고침 2] 앱 코드만 복사한다(config.py 없음). 파일 주인은 root 로 두어 app 계정이 코드를 고칠 수 없게 한다
COPY app.py ./

# [고침 3] ENV DB_PASSWORD 줄이 없다 → 비밀번호는 이미지에 없고, 실행할 때 --env-file .env 로만 넣는다

# [고침 4] 이 줄부터 root 가 아니라 app(uid 10001)으로 실행한다
USER app

# 앱이 듣는 포트 (문서용 표시)
EXPOSE 8000

# 앱 실행 (root 아님)
CMD ["python", "app.py"]
