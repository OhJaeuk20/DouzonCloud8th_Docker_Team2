# 서비스 하나당 이미지 하나: docker build --build-arg SERVICE=auth -t cooking-auth .
FROM python:3.13-slim
ARG SERVICE
RUN test -n "$SERVICE" || (echo "SERVICE build-arg 필요 (auth|recipe|timeline|meal|store)" && false)
# Trivy 보안 스캔 대응(12-16): 베이스 이미지의 Debian 패키지 중 패치가 이미 나온 것 반영
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/*
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SERVICE_NAME=${SERVICE}
WORKDIR /app
COPY requirements-common.txt /tmp/req-common.txt
COPY services/${SERVICE}/requirements.txt /tmp/req-service.txt
RUN pip install --no-cache-dir -r /tmp/req-common.txt -r /tmp/req-service.txt \
 # Trivy 보안 스캔 대응(12-17): pip이 자기 안에 내장해 둔 옛 버전 msgpack·urllib3(+ bom.cdx.json의 setuptools 70.3.0
 # 명시)가 실제로 설치한 적도, 코드가 쓴 적도 없는데 python-pkg 취약점으로 같이 잡힘. 런타임에 pip 자체가 필요 없어서
 # 빌드 끝나면 지운다 — 우리가 pip install한 실제 패키지(fastapi 등)는 그대로 site-packages에 남아 영향 없음
 && pip uninstall -y pip
COPY common ./common
COPY services/__init__.py ./services/__init__.py
COPY services/${SERVICE} ./services/${SERVICE}
COPY certs ./certs
RUN ln -s /app/services/${SERVICE} /app/service && useradd -r -u 10001 app
USER app
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=2)"
CMD ["opentelemetry-instrument", "uvicorn", "service.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
