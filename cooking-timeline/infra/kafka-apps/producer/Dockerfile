FROM python:3.12-slim
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY watcher_producer.py ./
RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir kafka-python python-dotenv requests
CMD ["python", "-u", "watcher_producer.py"]
