#!/bin/bash
# worker4(mariadb1)가 처음 만들어질 때 한 번만 실행된다. worker5(mariadb2)에는 복제로 전달된다.
# DB 와 계정 7종을 만든다. 비밀번호는 컨테이너 환경변수(.env)에서 읽는다(보안상 생략).
# 접속 허용 주소를 계정마다 좁혔다: 복제는 DB 서버 2대, maxscale 은 worker2, 지표 수집은 같은 서버의 Alloy 만.
docker_process_sql --database=mysql <<SQL
CREATE DATABASE IF NOT EXISTS yorijori DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

-- 복제 계정 (worker4 <-> worker5)
CREATE USER IF NOT EXISTS 'repl'@'192.168.0.226' IDENTIFIED BY '${DB_REPL_PW}';
CREATE USER IF NOT EXISTS 'repl'@'192.168.0.227' IDENTIFIED BY '${DB_REPL_PW}';
GRANT REPLICATION SLAVE ON *.* TO 'repl'@'192.168.0.226';
GRANT REPLICATION SLAVE ON *.* TO 'repl'@'192.168.0.227';

-- MaxScale 계정 (worker2 에서만): 감시, 자동 승격, 접속 중계에 필요한 권한
CREATE USER IF NOT EXISTS 'maxscale'@'192.168.0.222' IDENTIFIED BY '${DB_MAXSCALE_PW}';
GRANT SELECT ON mysql.* TO 'maxscale'@'192.168.0.222';
GRANT SHOW DATABASES, RELOAD, PROCESS, EVENT, SET USER, READ_ONLY ADMIN, BINLOG ADMIN, CONNECTION ADMIN,
      REPLICATION SLAVE ADMIN, REPLICATION MASTER ADMIN, REPLICA MONITOR, BINLOG MONITOR ON *.* TO 'maxscale'@'192.168.0.222';

-- 지표 수집 계정 (같은 서버의 Alloy 만)
CREATE USER IF NOT EXISTS 'exporter'@'172.31.36.1' IDENTIFIED BY '${DB_EXPORTER_PW}' WITH MAX_USER_CONNECTIONS 3;
GRANT PROCESS, REPLICA MONITOR, BINLOG MONITOR, SELECT ON *.* TO 'exporter'@'172.31.36.1';

-- 백엔드 계정: 읽기·쓰기만 (표를 지우거나 바꾸지 못함)
CREATE USER IF NOT EXISTS 'yorijori'@'%' IDENTIFIED BY '${DB_APP_PW}';
GRANT SELECT, INSERT, UPDATE, DELETE ON yorijori.* TO 'yorijori'@'%';

-- 조회 전용 계정
CREATE USER IF NOT EXISTS 'yorijori_ro'@'%' IDENTIFIED BY '${DB_RO_PW}';
GRANT SELECT ON yorijori.* TO 'yorijori_ro'@'%';

-- 백업 계정 (컨테이너 안에서만)
CREATE USER IF NOT EXISTS 'backup'@'localhost' IDENTIFIED BY '${DB_BACKUP_PW}';
GRANT SELECT, SHOW VIEW, LOCK TABLES, EVENT, TRIGGER, RELOAD, BINLOG MONITOR ON *.* TO 'backup'@'localhost';
SQL
