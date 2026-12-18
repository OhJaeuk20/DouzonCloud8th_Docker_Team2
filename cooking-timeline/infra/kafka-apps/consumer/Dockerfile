FROM python:3.12-slim
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY consumer_mongo.py ./
COPY consumer_maria.py ./
RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir kafka-python python-dotenv pymongo pymysql
