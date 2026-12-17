FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DATA_DIR=/data
WORKDIR /app

COPY requirements-extra.txt ./
ARG EXTRAS=0
RUN if [ "$EXTRAS" = "1" ]; then pip install --no-cache-dir -r requirements-extra.txt; fi

COPY collect.py menus.txt ./

RUN useradd -r -u 10002 ytcollector && mkdir -p /data && chown ytcollector /data
USER ytcollector
VOLUME /data

STOPSIGNAL SIGTERM
ENTRYPOINT ["python3", "collect.py"]
CMD ["trending"]
