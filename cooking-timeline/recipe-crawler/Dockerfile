FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DATA_DIR=/data
WORKDIR /app

COPY requirements.txt requirements-extra.txt ./
ARG EXTRAS=0
RUN pip install --no-cache-dir -r requirements.txt \
 && if [ "$EXTRAS" = "1" ]; then pip install --no-cache-dir -r requirements-extra.txt; fi

COPY recipe_crawler ./recipe_crawler
COPY healthcheck.py ./

RUN useradd -r -u 10001 crawler && mkdir -p /data && chown crawler /data
USER crawler
VOLUME /data

HEALTHCHECK --interval=60s --timeout=10s --start-period=120s --retries=3 CMD ["python", "healthcheck.py"]
STOPSIGNAL SIGTERM
ENTRYPOINT ["python", "-m", "recipe_crawler"]
CMD ["all"]
